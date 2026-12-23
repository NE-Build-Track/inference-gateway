"""`POST /v1/audio/speech`: audio passed on as it arrives, charged by the characters of the text."""

import asyncio
import time
from decimal import Decimal

import httpx
import openai
import pytest
from livepeer_builder.testing import Fails, Reply
from test_native_http import BODIES, setup

from inference_gateway.accounting import reconcile_once
from inference_gateway.adapters.native_request import envelope
from inference_gateway.backends.native_selection import contract
from inference_gateway.core.accounting import Observation, Price
from inference_gateway.core.models import Characters, Finished
from inference_gateway.native import forward

PATH = "/v1/audio/speech"
AUDIO = Reply(content_type="audio/mpeg", chunks=(b"ID3", b"\xff\xfb\x00"))
# What the network's speech runner published on 23 December 2026, with other digests and image.
PUBLISHED = (
    '{"admission":"candidate","deployment_revision":"sha256:'
    + "4" * 64
    + '","endpoints":{"speech":'
    '{"path":"/v1/audio/speech","profile":"openai.speech.v1","stream_usage":"none",'
    '"usage":"speech.characters.v1"}},"inference_contract":1,"limits":{"context_tokens":128},'
    '"model_name":"kokoro","runner_id":"speech-kokoro","runtime":{"image":"example/speech@sha256:'
    + "3" * 64
    + '","name":"proxy"}}'
)


class Shop:
    """A speech model at $1 a character, and a prepaid customer."""

    def __init__(self, tmp_path, reply=AUDIO, credit="10"):
        self.app, self.engine, self.ledger, _ = setup("speech", reply, tmp_path)
        self.ledger.set_price(Price.by_character("s1", "m", "usd", Decimal(1_000_000)))
        self.user = self.ledger.create_user("Alice")
        self.key = self.ledger.create_key(self.user, "k", frozenset({"inference", "reports"}))[1]
        self.ledger.credit(self.user, Decimal(credit), "opening", "op-1")

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"Authorization": f"Bearer {self.key}"},
        )

    async def post(self, **changes):
        async with self.app.router.lifespan_context(self.app), self.client() as client:
            return await client.post(PATH, json={**BODIES["speech"], **changes})

    @property
    def rows(self):
        return self.ledger.rows(self.ledger.authenticate(self.key), 0, time.time() + 1)

    @property
    def money(self):
        found = self.ledger.balance(self.user)
        return Decimal(found["balance"]), Decimal(found["held"])


def test_the_networks_speech_runner_is_understood():
    class Published:
        metadata = PUBLISHED

    declared = contract(Published())
    assert declared is not None and set(declared.endpoints) == {"speech"}


async def test_the_openai_sdk_gets_audio_and_pays_by_the_character(tmp_path):
    shop = Shop(tmp_path)
    async with shop.app.router.lifespan_context(shop.app), shop.client() as transport:
        sdk = openai.AsyncOpenAI(
            api_key=shop.key, base_url="http://test/v1", http_client=transport, max_retries=0
        )
        spoken = await sdk.audio.speech.create(**BODIES["speech"])
        assert spoken.content == b"ID3\xff\xfb\x00"
        assert spoken.response.headers["content-type"] == "audio/mpeg"
        assert spoken.response.headers["x-request-id"].startswith("req_")
        assert [m.id async for m in sdk.models.list()] == ["m"]
        since = int(time.time()) - 60
        report = await transport.get(f"/v1/organization/usage/completions?start_time={since}")
        (bucket,) = report.json()["data"]
        assert bucket["gateway_unresolved_requests"] == 0
        assert bucket["results"][0]["num_model_requests"] == 1
    (row,) = shop.rows
    # An accented letter is one character, though it is two bytes.
    assert (row["characters"], row["retail_amount"]) == (5, "5.000000000")
    assert (row["outcome"], row["billing_status"], row["input_tokens"]) == (
        "succeeded",
        "charged",
        None,
    )
    assert shop.money == (5, 0)
    assert [report[-1] for report in shop.engine.jobs.usage_reports] == [{"characters": 5}]


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"input": ""}, "1 to 4096 characters"),
        ({"input": "x" * 4097}, "1 to 4096 characters"),
        ({"input": ["hi"]}, "1 to 4096 characters"),
        ({"stream_format": "sse"}, "audio only"),
    ],
)
async def test_what_cant_be_served_is_refused_by_name(tmp_path, changes, message):
    shop = Shop(tmp_path)
    answer = await shop.post(**changes)
    assert answer.status_code == 400 and message in answer.json()["error"]["message"]
    assert shop.engine.jobs.requests == [] and shop.rows == []


async def test_the_whole_price_is_held_before_it_runs(tmp_path):
    shop = Shop(tmp_path, credit="4.99")
    answer = await shop.post()  # Five characters.
    assert (answer.status_code, answer.json()["error"]["type"]) == (429, "insufficient_quota")
    assert shop.engine.jobs.requests == [] and shop.rows == []
    who = shop.ledger.authenticate(shop.key)
    shop.ledger.begin("r", who, "m", "livepeer", "openai", "character", 4)
    assert shop.money == (Decimal("4.99"), 4)


@pytest.mark.parametrize(
    "reply,status",
    [
        (Reply(content_type="audio/mpeg", chunks=()), 502),
        (Reply(content_type="application/json", chunks=(b'{"error":"no voice"}',)), 502),
        (Reply(status_code=400, content_type="application/json", chunks=(b"{}",)), 400),
    ],
)
async def test_an_answer_without_audio_is_free(tmp_path, reply, status):
    shop = Shop(tmp_path, reply)
    assert (await shop.post()).status_code == status
    assert shop.money == (10, 0)
    assert [(r["outcome"], r["retail_amount"]) for r in shop.rows] == [("failed", None)]


async def test_audio_that_breaks_off_is_free(tmp_path):
    cut = Reply(content_type="audio/mpeg", chunks=(b"ID3", Fails("network")))
    shop = Shop(tmp_path, cut)
    await shop.post()
    assert shop.money == (10, 0) and shop.rows[0]["outcome"] == "failed"


@pytest.mark.parametrize("heard,charged", [(True, [Characters(2)]), (False, [])])
async def test_leaving_once_audio_comes_pays_for_the_whole_text(heard, charged):
    class Stream:
        status_code, headers, job_id = 200, (("content-type", "audio/mpeg"),), "job"

        async def __aiter__(self):
            if heard:
                yield b"ID3"
            await asyncio.Event().wait()

        async def complete(self): ...
        async def disconnected(self): ...
        async def aclose(self): ...

    class Backend:
        async def open(self, _):
            return Stream()

    used, outcomes, listening = [], [], asyncio.Event()

    async def listen():
        request = envelope(b'{"model":"m","input":"hi"}', path=PATH, request_id="r")
        async with forward(
            Backend(),
            request,
            bind_job=lambda *_: None,
            record_usage=lambda _, usage: used.append(usage),
            record_outcome=lambda _, value: outcomes.append(value),
        ) as delivery:
            if not heard:
                listening.set()
            async for _ in delivery.body:
                listening.set()

    client = asyncio.create_task(listen())
    await listening.wait()
    client.cancel()
    await asyncio.gather(client, return_exceptions=True)
    assert (used, outcomes) == (charged, ["disconnected"])


async def test_audio_larger_than_a_kept_answer_is_delivered(tmp_path):
    big = Reply(content_type="audio/wav", chunks=(b"0" * (5 * 1024 * 1024),) * 2)
    answer = await Shop(tmp_path, big).post()
    assert answer.status_code == 200 and len(answer.content) == 10 * 1024 * 1024


async def test_a_token_price_doesnt_sell_speech(tmp_path):
    shop = Shop(tmp_path)
    shop.ledger.set_price(Price("t1", "m", "usd", Decimal(1), Decimal(1)))
    async with shop.app.router.lifespan_context(shop.app), shop.client() as client:
        assert (await client.post(PATH, json=BODIES["speech"])).status_code == 400
        assert (await client.get("/v1/models")).json()["data"] == []
    assert shop.engine.jobs.requests == []


async def test_a_lost_usage_report_is_sent_again(tmp_path):
    shop = Shop(tmp_path)
    who = shop.ledger.authenticate(shop.key)
    shop.ledger.begin("r", who, "m", "livepeer", "openai", "character", 3)
    shop.ledger.record_speech("r", Characters(3))
    shop.ledger.record_speech("r", Characters(3))  # Repeating it charges nothing more.
    with pytest.raises(ValueError, match="Conflicting"):
        shop.ledger.record_speech("r", Characters(4))
    shop.ledger.outcome("r", "succeeded")
    seen = []

    class Source:
        async def observe(self, request_id, job_id, usage, created):
            seen.append(usage)
            return Observation("none")

    await reconcile_once(shop.ledger, "livepeer", Source())
    assert seen == [Characters(3)] and shop.money == (7, 0)
    assert shop.rows[0]["billing_status"] == "charged"


def test_a_character_price_charges_only_characters():
    price = Price.by_character("v", "tts", "usd", Decimal("0.80"))
    assert price.charge_characters(4096) == Decimal("0.003276800")
    assert price.set_aside(characters=4096) == Decimal("0.003276800")
    with pytest.raises(ValueError):
        price.charge(Finished("stop", 1, 1))
    with pytest.raises(ValueError):
        price.charge_time(1)
