"""`/v1/audio/transcriptions` and `/translations`: charged by the recording's length."""

import json
import time
from decimal import Decimal

import httpx2
import openai
import pytest
from livepeer_builder.testing import Reply
from test_native_http import setup

from inference_gateway.accounting import reconcile_once
from inference_gateway.adapters import native_request
from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.adapters.recording import _clock, read_recording
from inference_gateway.core.accounting import REALTIME, Observation, Price
from inference_gateway.core.models import Seconds

PATH = "/v1/audio/transcriptions"
WORDS = "Good morning and welcome to the show today."
# As the network's Whisper runner answered on 23 December 2026, shortened.
ANSWER = {
    "task": "transcribe",
    "language": "",
    "duration": 10.88,
    "usage": {"type": "duration", "seconds": 11},
    "text": f"{WORDS} {WORDS}",
    "segments": [
        {"id": 0, "start": 0.0, "end": 5.32, "text": WORDS},
        {"id": 1, "start": 5.56, "end": 10.88, "text": WORDS},
    ],
}
# The same runner's own output for `text`, `srt` and `vtt`, which carries no usage.
RUNNERS_OWN = {
    "text": ("text/plain; charset=utf-8", f"{WORDS} {WORDS}"),
    "srt": (
        "application/x-subrip",
        f"1\n00:00:00,000 --> 00:00:05,320\n{WORDS}\n\n2\n00:00:05,560 --> 00:00:10,880\n{WORDS}\n",
    ),
    "vtt": (
        "text/vtt; charset=utf-8",
        f"WEBVTT\n\n00:00:00.000 --> 00:00:05.320\n{WORDS}\n\n"
        f"00:00:05.560 --> 00:00:10.880\n{WORDS}\n",
    ),
}
FILE = ("a.mp3", b"ID3\x00\r\n--\xff", "audio/mpeg")


def answers(value, status=200):
    raw = json.dumps(value).encode()
    return Reply(status_code=status, content_type="application/json", chunks=(raw[:9], raw[9:]))


class Shop:
    """A transcription model at $0.60 a minute, and a prepaid customer."""

    def __init__(self, tmp_path, reply=None, credit="10", endpoint="transcriptions"):
        self.app, self.engine, self.ledger, _ = setup(
            endpoint, answers(ANSWER) if reply is None else reply, tmp_path
        )
        self.ledger.set_price(Price.by_minute("w1", "m", "usd", Decimal("0.60"), Decimal(1)))
        self.user = self.ledger.create_user("Alice")
        self.key = self.ledger.create_key(self.user, "k", frozenset({"inference", "reports"}))[1]
        self.ledger.credit(self.user, Decimal(credit), "opening", "op-1")

    def client(self):
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app, raise_app_exceptions=False),
            base_url="http://test",
            headers={"Authorization": f"Bearer {self.key}"},
        )

    async def post(self, path=PATH, file=FILE, **fields):
        async with self.app.router.lifespan_context(self.app), self.client() as client:
            return await client.post(path, data={"model": "m", **fields}, files={"file": file})

    @property
    def rows(self):
        return self.ledger.rows(self.ledger.authenticate(self.key), 0, time.time() + 1)

    @property
    def money(self):
        found = self.ledger.balance(self.user)
        return Decimal(found["balance"]), Decimal(found["held"])


@pytest.mark.parametrize("endpoint", ["transcriptions", "translations"])
async def test_the_openai_sdk_gets_words_and_pays_for_the_recordings_length(tmp_path, endpoint):
    shop = Shop(tmp_path, endpoint=endpoint)
    async with shop.app.router.lifespan_context(shop.app), shop.client() as transport:
        sdk = openai.AsyncOpenAI(
            api_key=shop.key, base_url="http://test/v1", http_client=transport, max_retries=0
        )
        said = await getattr(sdk.audio, endpoint).create(model="m", file=FILE)
        assert said.text == f"{WORDS} {WORDS}"
        assert [m.id async for m in sdk.models.list()] == ["m"]
    sent = shop.engine.jobs.requests[0][1]
    assert sent.content_type.startswith("multipart/form-data; boundary=")
    assert sent.path == f"/v1/audio/{endpoint}" and FILE[1] in sent.raw_body
    # Nothing arrives until the whole transcript is written, however long that takes.
    assert sent.first_byte_timeout_s == sent.timeout_s
    (row,) = shop.rows
    assert (row["seconds"], row["retail_amount"], row["outcome"], row["billing_status"]) == (
        11,
        "0.110000000",
        "succeeded",
        "charged",
    )
    assert [e["reason"] for e in row["entries"]] == ["audio time"]
    assert shop.money == (Decimal("9.89"), 0)
    assert [report[-1] for report in shop.engine.jobs.usage_reports] == [{"audio_seconds": 11}]


@pytest.mark.parametrize("wanted", ["text", "srt", "vtt"])
async def test_text_and_subtitles_match_the_runners_own_and_are_charged(tmp_path, wanted):
    shop = Shop(tmp_path)
    answer = await shop.post(response_format=wanted, prompt="Ships, harbours")
    assert (answer.headers["content-type"], answer.text) == RUNNERS_OWN[wanted]
    assert shop.rows[0]["seconds"] == 11
    sent = shop.engine.jobs.requests[0][1].raw_body
    # The runner is asked for JSON, and nothing else in the form changes.
    asked = b"json" if wanted == "text" else b"verbose_json"
    assert b'name="response_format"\r\n\r\n' + asked + b"\r\n--" in sent
    assert b"Ships, harbours" in sent and FILE[1] in sent


@pytest.mark.parametrize("wanted", [None, "json", "verbose_json"])
async def test_json_passes_unchanged(tmp_path, wanted):
    shop = Shop(tmp_path)
    extra = (
        {} if wanted is None else {"response_format": wanted, "timestamp_granularities[]": "word"}
    )
    answer = await shop.post(**extra)
    assert answer.content == json.dumps(ANSWER).encode()
    assert answer.headers["content-type"] == "application/json"


async def test_silence_makes_empty_subtitles_and_part_seconds_round_up(tmp_path):
    quiet = {"text": "", "segments": [], "usage": {"type": "duration", "seconds": 2.1}}
    shop = Shop(tmp_path, answers(quiet))
    answer = await shop.post(response_format="vtt")
    assert (answer.status_code, answer.text) == (200, "WEBVTT\n\n")
    assert shop.rows[0]["seconds"] == 3


async def test_words_cant_break_out_of_a_subtitle(tmp_path):
    odd = {**ANSWER, "segments": [{"start": 3599.9996, "end": 3601, "text": " a --> b\n\n2\n"}]}
    answer = await Shop(tmp_path, answers(odd)).post(response_format="srt")
    assert answer.text == "1\n01:00:00,000 --> 01:00:01,000\na -> b 2\n"
    assert _clock(0.0004, ".") == "00:00:00.000"


@pytest.mark.parametrize(
    "value",
    [
        {"text": "hi"},
        {"text": "hi", "usage": {"type": "tokens", "total_tokens": 4}},
        {"text": "hi", "usage": {"type": "duration", "seconds": -1}},
        {"text": "hi", "usage": {"type": "duration", "seconds": True}},
        ["hi"],
    ],
)
async def test_an_answer_without_a_length_is_not_delivered_or_charged(tmp_path, value):
    shop = Shop(tmp_path, answers(value))
    assert (await shop.post()).status_code == 502
    assert shop.money == (10, 0) and shop.rows[0]["outcome"] == "failed"


async def test_subtitles_without_segments_are_not_charged(tmp_path):
    shop = Shop(tmp_path, answers({k: v for k, v in ANSWER.items() if k != "segments"}))
    assert (await shop.post(response_format="srt")).status_code == 502
    assert shop.money == (10, 0)


async def test_an_impossible_length_is_never_charged(tmp_path):
    shop = Shop(tmp_path, answers({"text": "hi", "usage": {"type": "duration", "seconds": 1e9}}))
    assert (await shop.post()).status_code == 200
    assert shop.money == (10, 0) and shop.rows[0]["billing_status"] == "pending"


async def test_the_runners_error_reaches_a_client_that_asked_for_subtitles(tmp_path):
    error = {"error": {"message": "file is empty", "type": "invalid_request_error"}}
    shop = Shop(tmp_path, answers(error, 400))
    answer = await shop.post(response_format="srt")
    assert (answer.status_code, answer.json()) == (400, error)
    assert answer.headers["content-type"] == "application/json"
    assert shop.money == (10, 0)


@pytest.mark.parametrize(
    "fields,message",
    [
        ({"stream": "true"}, "aren't streamed"),
        ({"response_format": "srt", "timestamp_granularities[]": "word"}, "verbose_json"),
        ({"model": ["m", "other"]}, "one model"),
        ({"model": ""}, "one model"),
        ({"response_format": ["json", "text"]}, "no field twice"),
    ],
)
async def test_what_cant_be_served_is_refused_by_name(tmp_path, fields, message):
    shop = Shop(tmp_path)
    answer = await shop.post(**fields)
    assert answer.status_code == 400 and message in answer.json()["error"]["message"]
    assert shop.engine.jobs.requests == [] and shop.rows == []


async def test_a_balance_must_cover_the_hold(tmp_path):
    shop = Shop(tmp_path, credit="0.99")
    answer = await shop.post()
    assert (answer.status_code, answer.json()["error"]["type"]) == (429, "insufficient_quota")
    assert shop.engine.jobs.requests == []


async def test_a_large_upload_is_named_and_reaches_no_runner(tmp_path):
    shop = Shop(tmp_path)
    answer = await shop.post(file=("a.wav", b"0" * native_request.MAX_BODY_BYTES))
    assert answer.status_code == 413 and "over 8 MiB" in answer.json()["error"]["message"]
    assert shop.engine.jobs.requests == [] and shop.rows == []


async def test_a_model_is_sold_only_where_its_runners_serve_it(tmp_path):
    shop = Shop(tmp_path)
    async with shop.app.router.lifespan_context(shop.app), shop.client() as client:
        chat = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
        assert (await client.post("/v1/chat/completions", json=chat)).status_code == 400
        assert (await client.post(PATH, json={"model": "m"})).status_code == 400
        form = {"data": {"model": "m"}, "files": {"file": FILE}}
        assert (await client.post("/v1/audio/translations", **form)).status_code == 400
        shop.ledger.set_price(Price("t1", "m", "usd", Decimal(1), Decimal(1)))
        assert "price" in (await client.post(PATH, **form)).json()["error"]["message"]
        assert (await client.get("/v1/models")).json()["data"] == []
    assert shop.engine.jobs.requests == []


def form(*parts, boundary="B", end="--B--\r\n"):
    return ("".join(f"--{boundary}\r\n{p}\r\n" for p in parts) + end).encode()


MODEL = 'Content-Disposition: form-data; name="model"\r\n\r\nm'
AUDIO = 'Content-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\nRIFF'
KIND = "multipart/form-data; boundary=B"


def test_a_plain_form_is_read():
    for kind in (KIND, 'Multipart/Form-Data;boundary="B"'):
        read = read_recording(form(MODEL, AUDIO), kind)
        assert (read.model, read.transcript, read.body) == ("m", None, form(MODEL, AUDIO))
    named = AUDIO.replace("a.wav", "a; name=model.wav")
    assert read_recording(form(MODEL, named), KIND).model == "m"


@pytest.mark.parametrize(
    "body,kind",
    [
        (form(MODEL, AUDIO), "application/json"),
        (form(MODEL, AUDIO), "multipart/form-data"),
        (form(MODEL, AUDIO), KIND + "; boundary=C"),
        (b"preamble\r\n" + form(MODEL, AUDIO), KIND),
        (form(MODEL, AUDIO) + b"--B\r\n", KIND),
        (form(MODEL, AUDIO, end=""), KIND),
        (form(MODEL, AUDIO, end="--Bx\r\n"), KIND),
        (form(MODEL), KIND),
        (form(AUDIO), KIND),
        (form(MODEL, AUDIO, AUDIO), KIND),
        (form(MODEL, MODEL.replace("\n\r\nm", "\n\r\nother"), AUDIO), KIND),
        (form(MODEL.replace('"model"', '"model"; name="other"'), AUDIO), KIND),
        (form(MODEL.replace('"model"', '"model"; name*=other'), AUDIO), KIND),
        (form(MODEL.replace('"model"', '"model"; filename="m"'), AUDIO), KIND),
        (form("Content-Transfer-Encoding: base64\r\n" + MODEL, AUDIO), KIND),
        (form(MODEL.replace("name=", "\r\n name="), AUDIO), KIND),
        (form(MODEL, AUDIO.replace('; filename="a.wav"', "")), KIND),
    ],
)
def test_a_form_another_parser_could_read_differently_is_refused(body, kind):
    with pytest.raises(RefusedRequest):
        read_recording(body, kind)


async def test_a_lost_report_is_sent_again_but_a_sessions_time_is_not_audio(tmp_path):
    shop, seen = Shop(tmp_path), {}
    who = shop.ledger.authenticate(shop.key)
    shop.ledger.begin("audio", who, "m", "livepeer", "openai", "minute", recording=True)
    assert shop.money[1] == 1  # The price's own hold, not the next minute.
    shop.ledger.begin("call", who, "m", "livepeer", REALTIME, "minute")
    assert shop.money[1] == Decimal("1.60")
    for request_id in ("audio", "call"):
        shop.ledger.record_measured(request_id, Seconds(5))
        shop.ledger.outcome(request_id, "succeeded")

    class Source:
        async def observe(self, request_id, job_id, usage, created):
            seen[request_id] = usage
            return Observation("none")

    await reconcile_once(shop.ledger, "livepeer", Source())
    assert seen == {"audio": Seconds(5), "call": None}
