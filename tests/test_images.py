"""Images: what is refused before it is paid, what an answer measures, and what it costs."""

import json
import time
from decimal import Decimal

import httpx
import pytest
from livepeer_builder.testing import FakeEngine, Reply, runner
from runner_helpers import runner_metadata
from test_native_http import setup

from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.adapters.pictures import MAX_IMAGES, ImagesObserver, images_asked
from inference_gateway.adapters.runner_metadata import PROFILES
from inference_gateway.app import create_app
from inference_gateway.catalog import CatalogError, load_catalog
from inference_gateway.config import LivepeerSettings, ModelRoute, Settings
from inference_gateway.core.accounting import Price
from inference_gateway.core.backend import BackendError
from inference_gateway.core.models import Finished, Images

PATH = "/v1/images/generations"
TWO = Reply(
    content_type="application/json",
    chunks=(b'{"created":1,"data":[{"b64_json":"aA=="},{"b64_json":"bg=="}]}',),
)


# --- What a request must look like ---------------------------------------------------------------


@pytest.mark.parametrize("n", [None, 1, 2, MAX_IMAGES])
def test_a_count_is_read_or_assumed(n):
    asked = images_asked({"model": "m", "prompt": "p"} if n is None else {"n": n})
    assert asked == (1 if n is None else n)


@pytest.mark.parametrize("n", [0, -1, MAX_IMAGES + 1, "1", 1.0, True, [], {}])
def test_a_count_outside_the_limit_is_refused(n):
    with pytest.raises(RefusedRequest, match=r"n must be a whole number"):
        images_asked({"n": n})


def test_streaming_images_are_refused():
    with pytest.raises(RefusedRequest, match="leave out stream"):
        images_asked({"stream": True})


# --- What an answer measures ---------------------------------------------------------------------


def test_an_answer_is_measured_by_the_images_in_it_and_never_more():
    observer = ImagesObserver(2, 1024)
    assert observer.so_far() is None  # Nothing is charged before the end.
    observer.feed(b'{"created":1,"data":[{"b64_json":"aA=="},{"b64_json":"bg=="},{"url":"u"}]}')
    assert observer.finish() == Images(2)


@pytest.mark.parametrize(
    "answer",
    [
        b'{"created":1}',
        b'{"data":[]}',
        b'{"data":[{}]}',
        b'{"data":[{"b64_json":""}]}',
        b'{"data":"none"}',
        b"[]",
    ],
)
def test_an_answer_with_no_images_is_a_failure(answer):
    observer = ImagesObserver(1, 1024)
    observer.feed(answer)
    with pytest.raises(BackendError):
        observer.finish()


def test_an_answer_that_is_not_json_is_a_failure():
    observer = ImagesObserver(1, 1024)
    observer.feed(b"not json")
    with pytest.raises(BackendError, match="not JSON"):
        observer.finish()


def test_an_answer_past_the_observation_limit_is_refused():
    observer = ImagesObserver(1, 8)
    with pytest.raises(BackendError, match="observation limit"):
        observer.feed(b"123456789")


# --- Through HTTP --------------------------------------------------------------------------------


async def images(app, secret, body):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(PATH, json=body, headers={"authorization": "Bearer " + secret})


@pytest.mark.parametrize(
    ("n", "charged"),
    [(1, 1), (2, 2), (MAX_IMAGES, 2), (0, None), (MAX_IMAGES + 1, None), ("1", None)],
)
async def test_the_endpoint_charges_only_for_the_images_that_arrived(n, charged, tmp_path):
    """Fewer arrive than were asked for: those, and never more."""
    app, engine, ledger, secret = setup("image_generations", TWO, tmp_path)
    async with app.router.lifespan_context(app):
        answer = await images(app, secret, {"model": "m", "prompt": "A quay", "n": n})
    paid = charged is not None
    assert answer.status_code == (200 if paid else 400), answer.text
    assert answer.content == (TWO.chunks[0] if paid else answer.content)
    assert len(engine.jobs.requests) == int(paid)
    if not paid:
        return
    (row,) = ledger.rows(ledger.authenticate(secret), 0, time.time() + 1)
    assert (row["images"], row["retail_amount"], row["billing_status"]) == (
        charged,
        f"{Decimal('0.02') * charged:.9f}",
        "charged",
    )
    assert row["input_tokens"] is None and row["output_tokens"] is None
    assert not engine.jobs.usage_reports  # An image count is the gateway's own measurement.


@pytest.mark.parametrize(
    "body,words",
    [
        ({"model": "m", "prompt": "p", "stream": True}, "stream"),
        ({"model": "m", "prompt": "p", "n": 0}, "n must be"),
        ({"model": "m", "prompt": "p", "n": 11}, "n must be"),
        ({"model": "other", "prompt": "p"}, "not available"),
    ],
)
async def test_what_is_refused_is_never_paid(body, words, tmp_path):
    app, engine, ledger, secret = setup("image_generations", TWO, tmp_path)
    async with app.router.lifespan_context(app):
        answer = await images(app, secret, body)
    assert answer.status_code == 400 and words in answer.text, answer.text
    assert not engine.jobs.requests


@pytest.mark.parametrize(
    "answer,expected",
    [
        (Reply(status_code=500, content_type="application/json", chunks=(b'{"error":{}}',)), 500),
        (Reply(content_type="application/json", chunks=(b'{"created":1,"data":[]}',)), 502),
    ],
)
async def test_an_answer_with_no_images_is_not_charged(answer, expected, tmp_path):
    """A runner's error reaches the client as sent; an answer with no images is a failure. Neither
    is charged."""
    app, engine, ledger, secret = setup("image_generations", answer, tmp_path)
    async with app.router.lifespan_context(app):
        got = await images(app, secret, {"model": "m", "prompt": "p"})
    assert got.status_code == expected
    (row,) = ledger.rows(ledger.authenticate(secret), 0, time.time() + 1)
    assert (row["images"], row["retail_amount"], row["outcome"]) == (None, None, "failed")
    assert not engine.jobs.usage_reports


# --- The metered gateway -------------------------------------------------------------------------


def image_engine():
    return FakeEngine(
        streaming=True,
        runners=[
            runner(
                "chat",
                metadata=runner_metadata("m", ("image_generations",)),
                orchestrator_url="https://orch",
            )
        ],
        replies={("chat", PATH): TWO},
    )


def gateway(engine, ledger):
    async def factory(_settings):
        return engine

    return create_app(
        settings=Settings(backend="livepeer", accounting_db=ledger.path),
        livepeer_settings=LivepeerSettings(
            routes=(ModelRoute(name="m", app="chat", mode="native"),)
        ),
        engine_factory=factory,
    )


def book(tmp_path, price):
    ledger = SQLiteLedger(str(tmp_path / "retail.db"))
    user = ledger.create_user("Alice")
    _, secret = ledger.create_key(user, "test", frozenset({"inference"}))
    ledger.set_price(price)
    return ledger, secret


async def test_a_model_with_no_image_price_is_refused(tmp_path):
    """Tokens are no fallback for a picture: the request is refused and never charged by tokens."""
    engine = image_engine()
    ledger, secret = book(tmp_path, Price("v1", "m", "usd", Decimal("1"), Decimal("2")))
    app = gateway(engine, ledger)
    async with app.router.lifespan_context(app):
        answer = await images(app, secret, {"model": "m", "prompt": "p"})
    # No price of this unit: refused before a job, so nothing ran and nothing was paid.
    assert answer.status_code == 400 and "retail price" in answer.text, answer.text
    assert not engine.jobs.requests


async def test_an_unmetered_gateway_needs_no_price():
    """Without a ledger there is no retail to charge, so the runner answers and nothing is
    billed."""
    app, engine, ledger, secret = setup("image_generations", TWO)
    assert ledger is None
    async with app.router.lifespan_context(app):
        answer = await images(app, secret, {"model": "m", "prompt": "p"})
    assert answer.status_code == 200 and answer.content == TWO.chunks[0]
    assert len(engine.jobs.requests) == 1


# --- What it costs -------------------------------------------------------------------------------


def test_an_image_price_charges_images_and_never_tokens():
    price = Price.by_image("a1", "flux", "usd", Decimal("0.02"))
    assert (price.unit, price.charge_images(3)) == ("image", Decimal("0.06"))
    with pytest.raises(ValueError):
        price.charge(Finished("stop", 1, 1))
    with pytest.raises(ValueError):
        Price("v", "chat", "usd", Decimal(1), Decimal(1)).charge_images(1)


def catalog_with(price, tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({"models": [{"name": "flux", "app": "a/i/flux", "price": price}]}))
    return str(path)


def test_a_catalog_sells_a_model_by_the_image(tmp_path):
    (price,) = load_catalog(catalog_with({"version": "a1", "per_image": "0.03"}, tmp_path)).prices
    assert (price.unit, price.charge_images(2)) == ("image", Decimal("0.06"))


@pytest.mark.parametrize(
    "rate,words",
    [
        ({"version": "a1", "per_image": "0.03", "input_per_million": "1"}, "replaces every other"),
        ({"version": "a1", "per_image": "0.03", "per_minute": "1"}, "replaces every other"),
        ({"version": "a1", "per_image": "-1"}, "per_image"),
    ],
)
def test_a_catalog_refuses_a_price_that_is_not_only_by_the_image(rate, words, tmp_path):
    with pytest.raises(CatalogError, match=words):
        load_catalog(catalog_with(rate, tmp_path))


# --- Discovery ------------------------------------------------------------------------------------


async def test_an_image_model_is_listed_only_for_the_sdk_that_can_call_it(tmp_path):
    ledger, secret = book(tmp_path, Price.by_image("a1", "m", "usd", Decimal("0.02")))
    app = gateway(image_engine(), ledger)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            listed = await client.get("/v1/models", headers={"authorization": "Bearer " + secret})
            anthropic = await client.get(
                "/v1/models",
                headers={"authorization": "Bearer " + secret, "anthropic-version": "2023-06-01"},
            )
    assert [m["id"] for m in listed.json()["data"]] == ["m"]
    assert anthropic.json()["data"] == []  # The Anthropic SDK has no images route.


def test_the_image_endpoint_is_a_published_profile():
    assert PROFILES["image_generations"] == {
        "path": "/v1/images/generations",
        "profile": "openai.images.generations.v1",
        "usage": "images.count.v1",
        "stream_usage": "none",
    }
