"""What a customer's SDK must get from each endpoint, and pay for it, on the mock network."""

import asyncio
import base64
import struct
from decimal import Decimal

import openai
import pytest
from network import IMAGE_PRICE, Network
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


CHECKS = [
    images_are_made_and_charged_by_the_image,
    pictures_are_edited_and_varied,
    a_runner_with_its_own_fields_works,
    only_images_that_arrive_are_charged,
    what_cant_be_served_is_refused_before_a_job,
]
