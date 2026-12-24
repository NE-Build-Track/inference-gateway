"""One file says what the gateway sells and for how much (docs/product-specs/catalog.md)."""

import json
import sqlite3
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from inference_gateway.adapters.ledger import SQLiteLedger
from inference_gateway.app import create_app
from inference_gateway.catalog import CatalogError, load_catalog
from inference_gateway.core.accounting import Price
from inference_gateway.core.models import Finished
from inference_gateway.runtime import load_livepeer_settings, load_settings

CHAT = {
    "name": "qwen",
    "app": "blueclaw/chat/qwen",
    "price": {
        "version": "qwen-1",
        "currency": "USD",
        "input_per_million": "0.50",
        "output_per_million": "3",
    },
}
VOICE = {
    "name": "voice",
    "app": "live/voice-agent",
    "mode": "realtime",
    "realtime": {
        "connect": {
            "style": "client_secret",
            "path": "/realtime",
            "secret_paths": {"current": "/realtime/client_secrets", "beta": "/session"},
        },
        "max_session_seconds": 600,
        "keepalive_path": "/healthz",
    },
    "price": {"version": "voice-1", "per_minute": "0.08"},
}

SPOKEN = {"version": "spoken-1", "per_million_characters": "0.80"}


def write(tmp_path, *models, text=None):
    path = tmp_path / "catalog.json"
    path.write_text(text if text is not None else json.dumps({"models": models}))
    return str(path)


def test_a_catalog_holds_routes_and_prices(tmp_path):
    catalog = load_catalog(write(tmp_path, CHAT, VOICE))
    chat, voice = catalog.routes
    assert (chat.name, chat.app, chat.mode, chat.realtime) == (
        "qwen",
        "blueclaw/chat/qwen",
        "native",
        None,
    )
    assert voice.realtime.connect.serves == {"current", "beta"}
    assert voice.realtime.max_session_seconds == 600 and not voice.realtime.allow_mcp
    assert catalog.prices == (
        Price("qwen-1", "qwen", "usd", Decimal("0.5"), Decimal(3)),
        Price.by_minute("voice-1", "voice", "usd", Decimal("0.08")),
    )


def test_the_deployments_example_loads():
    root = Path(__file__).parents[1] / "deploy/livepeer/gateway/config/catalog"
    catalog = load_catalog(str(root / "catalog.example.json"))
    assert [r.mode for r in catalog.routes] == ["native", "native", "native", "realtime"]
    assert [p.unit for p in catalog.prices] == ["token", "character", "minute", "minute"]


def test_the_environment_names_the_file_and_its_routes_are_used(tmp_path):
    env = {"GATEWAY_CATALOG_FILE": write(tmp_path, CHAT, VOICE)}
    settings = load_settings(env)
    assert [r.name for r in load_livepeer_settings(settings, env).routes] == ["qwen", "voice"]
    with pytest.raises(ValueError, match="not both"):
        load_settings({**env, "GATEWAY_MODEL_ROUTES": "[]"})


def changed(model, **values):
    return {**model, **values}


@pytest.mark.parametrize(
    "models,message",
    [
        ([changed(CHAT, modle="x")], "'qwen'.*modle"),
        ([changed(CHAT, disable_thinking=True)], "'qwen'.*mode validated"),
        ([changed(CHAT, realtime={})], "'qwen'.*mode realtime"),
        (
            [changed(CHAT, mode="validated", price={"version": "v", "per_minute": "1"})],
            "'qwen'.*priced by tokens",
        ),
        ([changed(VOICE, price={**VOICE["price"], "hold": "1"})], "takes no hold"),
        ([changed(VOICE, price=CHAT["price"])], "'voice'.*priced per_minute"),
        ([changed(CHAT, price={"version": "v"})], "'qwen'.*input_per_million"),
        ([changed(VOICE, price={**CHAT["price"], "per_minute": "1"})], "'voice'.*replaces"),
        ([changed(CHAT, price={**CHAT["price"], "input_per_million": "-1"})], "input_per_million"),
        ([changed(CHAT, price={**SPOKEN, "per_minute": "1"})], "only one of"),
        ([changed(CHAT, price={**SPOKEN, "input_per_million": "1"})], "characters replaces"),
        ([changed(CHAT, price={**SPOKEN, "hold": "1"})], "hold their whole charge"),
        ([changed(CHAT, mode="validated", price=SPOKEN)], "priced by tokens"),
        ([changed(VOICE, price=SPOKEN)], "'voice'.*priced per_minute"),
        ([CHAT, changed(VOICE, price={"version": "qwen-1", "per_minute": "1"})], "used twice"),
        (
            [CHAT, changed(CHAT, app="b", price={**CHAT["price"], "version": "qwen-2"})],
            "two prices",
        ),
        ([changed(VOICE, realtime={"connect": {"style": "client_secret"}})], "secret_paths"),
        ([changed(VOICE, realtime={"connect": {"path": "realtime"}})], "starts with /"),
        ([changed(VOICE, realtime={"max_session_seconds": 0})], "max_session_seconds"),
        (["qwen"], "model 1 must be an object"),
        ([], "at least one model"),
    ],
)
def test_a_mistake_names_the_model_and_the_setting(tmp_path, models, message):
    with pytest.raises(CatalogError, match=message):
        load_catalog(write(tmp_path, *models))


@pytest.mark.parametrize("text", ["{", '{"models":[],"models":[]}', "[]", '{"models":{}}'])
def test_a_file_that_is_no_catalog_is_refused(tmp_path, text):
    with pytest.raises(CatalogError, match="catalog.json"):
        load_catalog(write(tmp_path, text=text))
    with pytest.raises(CatalogError, match="nowhere"):
        load_catalog(str(tmp_path / "nowhere.json"))


async def start(tmp_path, *models):
    env = {
        "GATEWAY_CATALOG_FILE": write(tmp_path, *models),
        "GATEWAY_ACCOUNTING_DB": str(tmp_path / "gateway.db"),
    }
    app = create_app(settings=load_settings(env))
    async with app.router.lifespan_context(app):
        pass
    return SQLiteLedger(env["GATEWAY_ACCOUNTING_DB"])


def active(ledger):
    return {p["model"]: p["version"] for p in ledger.prices() if p["active"]}


async def test_the_file_gives_a_first_price_and_the_database_decides_after(tmp_path, caplog):
    ledger = await start(tmp_path, CHAT, VOICE)
    await start(tmp_path, CHAT, VOICE)
    assert active(ledger) == {"qwen": "qwen-1", "voice": "voice-1"} and len(ledger.prices()) == 2
    assert "catalog_price_ignored" not in caplog.text
    ledger.set_price(Price.by_minute("voice-2", "voice", "usd", Decimal("0.10")))
    await start(tmp_path, CHAT, VOICE)
    assert active(ledger) == {"qwen": "qwen-1", "voice": "voice-2"} and len(ledger.prices()) == 3
    assert '"event": "catalog_price_ignored", "model": "voice"' in caplog.text
    ledger.retire_price("qwen-1")
    await start(tmp_path, CHAT, VOICE)  # A restart doesn't put a retired model back on sale.
    assert active(ledger) == {"voice": "voice-2"}
    assert '"event": "model_not_for_sale", "model": "qwen"' in caplog.text
    with pytest.raises(ValueError):
        ledger.retire_price("missing")


async def test_a_version_never_changes_its_price(tmp_path):
    ledger = await start(tmp_path, CHAT)
    taken = changed(VOICE, price={"version": "qwen-1", "per_minute": "0.01"})
    first = changed(CHAT, name="new", app="new", price={**CHAT["price"], "version": "new-1"})
    with pytest.raises(ValueError, match="'qwen-1' of 'voice' was already used"):
        await start(tmp_path, first, taken)
    assert active(ledger) == {"qwen": "qwen-1"}  # Not even the other model's.
    with sqlite3.connect(ledger.path) as db, pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE prices SET input_rate='0.01' WHERE version='qwen-1'")


async def test_a_model_without_a_price_of_its_own_kind_is_reported_not_fatal(tmp_path, caplog):
    unpriced = {k: v for k, v in VOICE.items() if k != "price"}
    ledger = await start(tmp_path, CHAT, unpriced)
    ledger.set_price(Price("cli-1", "voice", "usd", Decimal(1), Decimal(1)))
    await start(tmp_path, CHAT, unpriced)
    assert caplog.text.count('"event": "model_not_for_sale", "model": "voice"') == 2
    ledger.set_price(Price.by_minute("cli-2", "voice", "usd", Decimal(1)))
    caplog.clear()
    await start(tmp_path, CHAT, unpriced)
    assert "model_not_for_sale" not in caplog.text


async def test_a_transcription_model_sold_by_the_minute_is_for_sale(tmp_path, caplog):
    whisper = {"name": "whisper", "app": "audio/whisper"}
    ledger = await start(tmp_path, whisper)
    assert '"event": "model_not_for_sale", "model": "whisper"' in caplog.text
    ledger.set_price(Price.by_minute("whisper-1", "whisper", "usd", Decimal("0.0018")))
    caplog.clear()
    await start(tmp_path, whisper)
    assert "model_not_for_sale" not in caplog.text


def cli(tmp_path, *arguments, **env):
    return subprocess.run(
        [sys.executable, "-m", "inference_gateway.cli", "--db", str(tmp_path / "cli.db")]
        + list(arguments),
        capture_output=True,
        text=True,
        env=env,
    )


def test_the_cli_sets_and_retires_prices(tmp_path):
    common = ("prices", "set", "--model", "voice", "--version", "v1")
    assert cli(tmp_path, *common, "--per-minute", "0.08").returncode == 0
    (price,) = json.loads(cli(tmp_path, "prices", "list").stdout)
    assert (price["unit"], price["per_minute"]) == ("minute", "0.08")
    assert "--per-minute, --per-million-characters or --per-image" in " ".join(
        cli(tmp_path, *common).stderr.split()
    )
    both = cli(tmp_path, *common, "--per-minute", "1", "--input-per-million", "1")
    assert "replaces the token rates" in both.stderr
    twice = cli(tmp_path, *common, "--per-minute", "1", "--per-million-characters", "1")
    assert "replaces the token rates" in twice.stderr
    speech = ("prices", "set", "--model", "tts", "--version", "s1")
    assert cli(tmp_path, *speech, "--per-million-characters", "0.80").returncode == 0
    spoken = json.loads(cli(tmp_path, "prices", "list").stdout)[0]
    assert (spoken["unit"], spoken["per_million_characters"]) == ("character", "0.80")
    pictures = ("prices", "set", "--model", "art", "--version", "a1", "--per-image", "0.03")
    assert cli(tmp_path, *pictures).returncode == 0
    drawn = json.loads(cli(tmp_path, "prices", "list").stdout)[0]
    assert (drawn["unit"], drawn["per_image"]) == ("image", "0.03")
    assert "take no --hold" in cli(tmp_path, *pictures, "--hold", "1").stderr
    assert cli(tmp_path, "prices", "retire", "a1").returncode == 0
    assert cli(tmp_path, "prices", "retire", "s1").returncode == 0
    assert cli(tmp_path, "prices", "retire", "v1").returncode == 0
    assert [p["active"] for p in json.loads(cli(tmp_path, "prices", "list").stdout)] == [0, 0, 0]


def test_a_minute_price_charges_time_and_never_tokens():
    price = Price.by_minute("v", "voice", "usd", Decimal("0.08"))
    assert [price.charge_time(s) for s in (0, 1, 60, 90)] == [
        Decimal(0),
        Decimal("0.001333333"),
        Decimal("0.08"),
        Decimal("0.12"),
    ]
    with pytest.raises(ValueError):
        price.charge(Finished("stop", 1, 1))
    with pytest.raises(ValueError):
        Price("v", "chat", "usd", Decimal(1), Decimal(1)).charge_time(1)
