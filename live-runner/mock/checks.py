"""What a customer's SDK must get from each endpoint, and pay for it, on the mock network."""

import asyncio
import base64
import struct
from decimal import Decimal
from typing import Any

import openai
import pytest
from network import IMAGE_PRICE, MILLIONTH, Network
from runner import picture

SMALL = ("small.png", picture("64x64"), "image/png")


def size_of(image: str | None) -> tuple[int, int]:
    raw = base64.b64decode(image or "")
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


async def settled(net: Network, count: int) -> list[Decimal]:
    """What each request was charged, once all of them have ended and nothing is held."""
    for _ in range(100):
        rows = net.rows
        if len(rows) == count and all(r["outcome"] != "running" for r in rows):
            break
        await asyncio.sleep(0.05)
    charges = [Decimal(r["retail_amount"] or 0) for r in net.rows]
    assert len(charges) == count
    assert net.money == (sum(charges), 0)
    return charges


async def images_are_made_and_charged_by_the_image(net: Network) -> None:
    async with net.client() as sdk:
        two = await sdk.images.generate(model="mock-image", prompt="A quay", n=2, size="512x512")
        assert [size_of(i.b64_json) for i in two.data or []] == [(512, 512)] * 2
        # Four detailed pictures are about 17 MB, more than any other answer may be.
        four = await sdk.images.generate(model="mock-image", prompt="A quay [[large]]", n=4)
        assert [size_of(i.b64_json) for i in four.data or []] == [(1024, 1024)] * 4
        linked = await sdk.images.generate(
            model="mock-image", prompt="A quay", response_format="url"
        )
        assert linked.data and linked.data[0].url == "https://images.example/0.png"
        assert {"mock-image", "mock-flux"} <= {m.id async for m in sdk.models.list()}
        assert (await sdk.models.retrieve("mock-image")).id == "mock-image"
    assert await settled(net, 3) == [2 * IMAGE_PRICE, 4 * IMAGE_PRICE, IMAGE_PRICE]


async def pictures_are_edited_and_varied(net: Network) -> None:
    async with net.client() as sdk:
        edited = await sdk.images.edit(
            model="mock-image", image=[SMALL, SMALL], mask=SMALL, prompt="At night", size="256x256"
        )
        assert [size_of(i.b64_json) for i in edited.data or []] == [(256, 256)]
        one = await sdk.images.edit(model="mock-image", image=SMALL, prompt="At night", n=3)
        assert len(one.data or []) == 3
        varied = await sdk.images.create_variation(
            model="mock-image", image=SMALL, n=2, size="256x256"
        )
        assert len(varied.data or []) == 2
    assert await settled(net, 3) == [IMAGE_PRICE, 3 * IMAGE_PRICE, 2 * IMAGE_PRICE]
    assert net.calls == ["/v1/images/edits", "/v1/images/edits", "/v1/images/variations"]


async def a_runner_with_its_own_fields_works(net: Network) -> None:
    async with net.client() as sdk:
        made = await sdk.images.generate(
            model="mock-flux", prompt="A quay", extra_body={"width": 512, "height": 256, "seed": 7}
        )
        assert made.data and size_of(made.data[0].b64_json) == (512, 256)
        with pytest.raises(openai.BadRequestError, match="n must be 1"):
            await sdk.images.generate(model="mock-flux", prompt="A quay", n=2)
    assert await settled(net, 2) == [IMAGE_PRICE, 0]


async def only_images_that_arrive_are_charged(net: Network) -> None:
    async with net.client() as sdk:

        async def make(prompt: str) -> int:
            made = await sdk.images.generate(model="mock-image", prompt=prompt, n=2, size="256x256")
            return len(made.data or [])

        assert await make("[[fewer]]") == 1
        assert await make("[[extra]]") == 3  # One more than asked for, and not charged.
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await make("[[fail]]")
        with pytest.raises(openai.InternalServerError) as empty:
            await make("[[none]]")
        assert empty.value.status_code == 502
        with pytest.raises(openai.APITimeoutError):
            await sdk.with_options(timeout=0.5).images.generate(
                model="mock-image", prompt="[[slow 2]]"
            )
    assert await settled(net, 5) == [IMAGE_PRICE, 2 * IMAGE_PRICE, 0, 0, 0]
    assert net.rows[-1]["outcome"] == "disconnected"


async def what_cant_be_served_is_refused_before_a_job(net: Network) -> None:
    async with net.client() as sdk, net.http() as http:
        for n in (0, 11):
            with pytest.raises(openai.BadRequestError, match="from 1 to 10"):
                await sdk.images.generate(model="mock-image", prompt="A quay", n=n)
            with pytest.raises(openai.BadRequestError, match="from 1 to 10"):
                await sdk.images.edit(model="mock-image", image=SMALL, prompt="A quay", n=n)
        with pytest.raises(openai.BadRequestError, match="aren't streamed"):
            await sdk.images.generate(model="mock-image", prompt="A quay", stream=True)
        with pytest.raises(openai.BadRequestError, match="aren't streamed"):
            await sdk.images.edit(model="mock-image", image=SMALL, prompt="A quay", stream=True)
        with pytest.raises(openai.BadRequestError, match="one model"):
            await sdk.images.edit(image=SMALL, prompt="A quay")
        with pytest.raises(openai.BadRequestError, match="not available on this endpoint"):
            await sdk.images.edit(model="mock-flux", image=SMALL, prompt="A quay")
        big = {"image": ("big.png", bytes(9 * 1024 * 1024), "image/png")}
        fields = {"model": "mock-image", "prompt": "A quay"}
        answer = await http.post("/v1/images/edits", data=fields, files=big)
        assert answer.status_code == 413
    # Two images cost 0.06, so a customer with 0.05 may buy one.
    async with net.client(api_key=net.customer("0.05")) as poor:
        with pytest.raises(openai.RateLimitError) as refused:
            await poor.images.generate(model="mock-image", prompt="A quay", n=2)
        assert refused.value.code == "credit_balance_exhausted"
        await poor.images.generate(model="mock-image", prompt="A quay", size="256x256")
    assert net.calls == ["/v1/images/generations"]
    assert net.rows == []


async def texts_are_embedded(net: Network) -> None:
    async with net.client(strict=False) as sdk:
        # The SDK asks for base64 and decodes it, unless told which form to use.
        packed = await sdk.embeddings.create(
            model="mock-embedding", input=["two words", "and three words"], dimensions=8
        )
        assert [(e.index, e.embedding) for e in packed.data] == [(0, [0.5] * 8), (1, [0.5] * 8)]
        plain = await sdk.embeddings.create(
            model="mock-embedding", input=[5, 6, 7], encoding_format="float"
        )
        assert len(plain.data[0].embedding) == 1024
        # 2,000 texts of 1,024 numbers come to 11 MB, more than most answers may be.
        many = await sdk.embeddings.create(model="mock-embedding", input=["word"] * 2000)
        assert len(many.data) == 2000
        with pytest.raises(openai.InternalServerError) as unmeasured:
            await sdk.embeddings.create(model="mock-embedding", input="[[none]]")
        assert unmeasured.value.status_code == 502
        assert "mock-embedding" in {m.id async for m in sdk.models.list()}
    assert await settled(net, 4) == [5 * MILLIONTH, 3 * MILLIONTH, 2000 * MILLIONTH, 0]


async def questions_are_decided(net: Network) -> None:
    dot = "data:image/png;base64," + base64.b64encode(SMALL[1]).decode()
    ask: Any = {"model": "mock-decision"}
    async with net.client() as sdk:
        made = await sdk.decisions.create(
            **ask,
            input="Is the harbour busy?",
            questions=[
                {"type": "predicate", "name": "busy", "instructions": "Is it?"},
                {
                    "type": "choice",
                    "instructions": "Which?",
                    "choices": [{"value": "yes"}, {"value": False}],
                },
                {"type": "score", "instructions": "How?", "levels": [{"label": "a"}]},
                {"type": "predicate", "instructions": "[[refuse]]"},
            ],
        )
        assert [a.type for a in made.answers] == ["predicate", "choice", "score", "refusal"]
        predicate: Any = {"type": "predicate", "instructions": "Is it a boat?"}

        def seen(url: str) -> Any:
            return [{"role": "user", "content": [{"type": "input_image", "image_url": url}]}]

        await sdk.decisions.create(**ask, input=seen(dot), questions=[predicate])
        for link in ("https://images.example/a.png", "/etc/passwd", "data:text/plain;base64,aA=="):
            with pytest.raises(openai.BadRequestError, match="data URL"):
                await sdk.decisions.create(**ask, input=seen(link), questions=[predicate])
        assert "mock-decision" in {m.id async for m in sdk.models.list()}
    charges = await settled(net, 2)
    assert charges[0] == (4 + 4 * 2) * MILLIONTH


async def text_is_moderated_by_the_character(net: Network) -> None:
    async with net.client() as sdk:
        one = await sdk.moderations.create(model="mock-moderation", input="kill")
        assert one.results[0].flagged and one.results[0].categories.violence
        two = await sdk.moderations.create(
            model="mock-moderation", input=[{"type": "text", "text": "héllo"}]
        )
        assert not two.results[0].flagged
        both = await sdk.moderations.create(model="mock-moderation", input=["one", "three"])
        assert len(both.results) == 2
        with pytest.raises(openai.InternalServerError):
            await sdk.moderations.create(model="mock-moderation", input="[[none]]")
        picture_url: Any = [{"type": "image_url", "image_url": {"url": "https://a.example/b"}}]
        for unusable in (picture_url, [], "", ["one", ""]):
            with pytest.raises(openai.BadRequestError, match="list of texts"):
                await sdk.moderations.create(model="mock-moderation", input=unusable)
        with pytest.raises(openai.BadRequestError, match="Name a model"):
            await sdk.moderations.create(input="kill")
        assert "mock-moderation" in {m.id async for m in sdk.models.list()}
    assert await settled(net, 4) == [4 * MILLIONTH, 5 * MILLIONTH, 8 * MILLIONTH, 0]


async def older_completions_work(net: Network) -> None:
    ask: Any = {"model": "mock-text", "prompt": "How is the harbour"}
    async with net.client(strict=False) as sdk:
        whole = await sdk.completions.create(**ask)
        assert whole.choices[0].text == "All is well"
        plain = [e async for e in await sdk.completions.create(**ask, stream=True)]
        assert "".join(e.choices[0].text for e in plain) == "All is well"
        assert all(e.usage is None for e in plain)  # It asked for none, so it sees none.
        counted = [
            e
            async for e in await sdk.completions.create(
                **ask, stream=True, stream_options={"include_usage": True}
            )
        ]
        assert [e.usage.total_tokens for e in counted if e.usage] == [7]
        async for _ in await sdk.completions.create(
            model="mock-text", prompt="[[slow 1]] please", stream=True
        ):
            break  # A client that leaves after one word.
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await sdk.completions.create(model="mock-text", prompt="[[fail]]")
        assert "mock-text" not in {m.id async for m in sdk.models.list()}
    full = (4 + 3 * 2) * MILLIONTH
    charges = await settled(net, 5)
    assert charges[:3] == [full] * 3 and charges[4] == 0
    assert charges[3] in {(3 + n * 2) * MILLIONTH for n in (1, 2)}


async def conversations_are_compacted_and_counted(net: Network) -> None:
    async with net.client() as sdk, net.anthropic() as claude:
        short = await sdk.responses.compact(model="mock-text", input="a long story")
        assert short.output[0].type == "compaction"
        counted = await sdk.responses.input_tokens.count(model="mock-text", input="a long story")
        assert counted.input_tokens == 3
        message: Any = [{"role": "user", "content": "a long story"}]
        assert (
            await claude.messages.count_tokens(model="mock-text", messages=message)
        ).input_tokens == 3
        assert (
            await claude.beta.messages.count_tokens(model="mock-text", messages=message)
        ).input_tokens == 3
        for call in (sdk.responses.compact, sdk.responses.input_tokens.count):
            with pytest.raises(openai.BadRequestError, match="doesn't store responses"):
                await call(model="mock-text", previous_response_id="resp_1")
        with pytest.raises(openai.BadRequestError, match="isn't streamed"):
            await sdk.responses.compact(
                model="mock-text", input="a story", extra_body={"stream": True}
            )
    # Compaction is charged like a response. Counting is free.
    assert await settled(net, 4) == [(3 + 2 * 2) * MILLIONTH, 0, 0, 0]
    assert all(row["billing_status"] == "charged" for row in net.rows)


CHECKS = [
    texts_are_embedded,
    questions_are_decided,
    text_is_moderated_by_the_character,
    older_completions_work,
    conversations_are_compacted_and_counted,
    images_are_made_and_charged_by_the_image,
    pictures_are_edited_and_varied,
    a_runner_with_its_own_fields_works,
    only_images_that_arrive_are_charged,
    what_cant_be_served_is_refused_before_a_job,
]
