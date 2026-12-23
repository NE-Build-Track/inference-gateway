"""Image prices and records. `live-runner/mock` checks the endpoints themselves."""

import time
from decimal import Decimal

import httpx2
import pytest
from livepeer_builder.testing import Reply
from test_native_http import setup

from inference_gateway.accounting import reconcile_once
from inference_gateway.adapters.alterations import RefusedRequest
from inference_gateway.adapters.pictures import read_pictures
from inference_gateway.catalog import CatalogPrice
from inference_gateway.core.accounting import Observation, Price
from inference_gateway.core.models import Finished, Images

ANSWER = Reply(
    content_type="application/json", chunks=(b'{"created":1,"data":[{"b64_', b'json":"aA=="}]}')
)


def test_an_image_price_charges_only_images():
    price = CatalogPrice(version="a1", per_image="0.03").of("art")
    assert (price.unit, price.charge_images(3)) == ("image", Decimal("0.09"))
    assert price.set_aside(count=10) == Decimal("0.3")
    with pytest.raises(ValueError):
        price.charge(Finished("stop", 1, 1))
    with pytest.raises(ValueError):
        Price.by_character("s", "m", "usd", Decimal(1)).charge_images(1)
    assert Price.by_image("f", "m", "usd", Decimal(0)).set_aside(count=10) == 0


async def test_a_lost_usage_report_is_sent_again_and_the_operator_sees_the_images(tmp_path):
    app, _, ledger, secret = setup("image_generations", ANSWER, tmp_path)
    ledger.set_price(Price.by_image("a1", "m", "usd", Decimal("0.03")))
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            answer = await client.post(
                "/v1/images/generations",
                json={"model": "m", "prompt": "A quay", "n": None},
                headers={"Authorization": f"Bearer {secret}"},
            )
    assert answer.status_code == 200
    seen = []

    class Source:
        async def observe(self, request_id, job_id, usage, created):
            seen.append(usage)
            return Observation("observed", job_id, "0.02", "usd", usage_reported=len(seen) > 1)

    with ledger.connection() as db:
        db.execute("UPDATE requests SET next_reconcile=0")
    await reconcile_once(ledger, "livepeer", Source())
    assert seen == [Images(1)]
    (row,) = ledger.rows(ledger.authenticate(secret), 0, time.time() + 1)
    assert (row["images"], row["retail_amount"], row["billing_status"]) == (
        1,
        "0.030000000",
        "charged",
    )


def form(*parts):
    lines = [f"--b\r\nContent-Disposition: form-data; {p}\r\n\r\n{v}\r\n" for p, v in parts]
    return ("".join(lines) + "--b--\r\n").encode()


IMAGE = ('name="image"; filename="a.png"', "x")
MODEL = ('name="model"', "m")


def test_a_form_names_one_model_and_a_count():
    kind = "multipart/form-data; boundary=b"
    assert read_pictures(form(IMAGE, MODEL), kind) == ("m", 1)
    several = ('name="image[]"; filename="a.png"', "x")
    assert read_pictures(form(several, several, MODEL, ('name="n"', "3")), kind) == ("m", 3)
    refused = [
        (IMAGE,),
        (MODEL,),
        (IMAGE, MODEL, MODEL),
        (IMAGE, ('name="model"; filename="m"', "m")),
        (('name="image"', "x"), MODEL),
        (IMAGE, MODEL, ('name="n"', "0")),
        (IMAGE, MODEL, ('name="n"', "1.0")),
        (IMAGE, MODEL, ('name="n"', "2"), ('name="n"', "1")),
        (IMAGE, MODEL, ('name="stream"', "true")),
    ]
    for parts in refused:
        with pytest.raises(RefusedRequest):
            read_pictures(form(*parts), kind)
