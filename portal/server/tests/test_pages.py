"""Serving the built pages, and what an operator can set."""

import json
import sqlite3

import pytest

from inference_portal.addresses import network
from inference_portal.settings import SettingsError, load
from inference_portal.store import Store

ENV = {
    "PORTAL_KIND": "staff",
    "PORTAL_PUBLIC_URL": "http://localhost:8002/",
    "PORTAL_GATEWAY_URL": "http://gateway:8001",
    "PORTAL_GATEWAY_KEY": "gw_secret",
    "PORTAL_EMAIL_FROM": "codes@example.org",
    "PORTAL_STAFF_EMAILS": "Zoe@Example.com, yan@example.com,",
    "RESEND_API_KEY": "re_secret",
}


def test_the_app_is_served_at_every_page_of_its_own(customers):
    browser = customers.browser()
    for path in ("/", "/keys", "/usage/2026-12", "/?a=b"):
        page = browser.get(path)
        assert (page.status_code, page.text) == (200, "the app")
        assert page.headers["cache-control"] == "no-cache"
        assert page.headers["content-type"].startswith("text/html")
    script = browser.get("/assets/app-1a2b.js")
    assert "immutable" in script.headers["cache-control"]
    assert "javascript" in script.headers["content-type"]
    assert browser.get("/healthz").json() == {"status": "ok"}


@pytest.mark.parametrize(
    "path",
    [
        "/assets/gone.js",
        "/../secret.txt",
        "/..%2Fsecret.txt",
        "/assets/..%2F..%2Fsecret.txt",
        "//etc/passwd.txt",
        "/api",
        "/api/nothing",
    ],
)
def test_nothing_outside_the_site_is_served(customers, path):
    page = customers.browser().get(path)
    assert page.status_code == 404 and "outside" not in page.text


def test_only_the_page_of_models_can_be_indexed(portals):
    public, private = portals("customer").browser(), portals("staff").browser()
    models = public.get("/models")
    assert models.text == "the models" and "x-robots-tag" not in models.headers
    for browser, path in ((public, "/"), (public, "/api/prices"), (private, "/models")):
        assert browser.get(path).headers["x-robots-tag"] == "noindex"


def test_a_page_runs_only_its_own_scripts_and_in_no_frame(customers):
    page = customers.browser().get("/")
    policy = page.headers["content-security-policy"]
    assert "script-src 'self';" in policy and "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy and page.headers["x-content-type-options"] == "nosniff"
    refused = customers.browser().post("/api/sign-out", headers={"Origin": "null"})
    assert refused.status_code == 403 and "content-security-policy" in refused.headers


def test_a_portal_without_a_built_site_says_so(portals):
    browser = portals("customer", site=None).browser()
    assert browser.get("/").status_code == 404 and browser.get("/healthz").status_code == 200


def test_the_settings_are_read(tmp_path):
    (tmp_path / "brand.json").write_text(json.dumps({"name": "Other"}))
    settings = load(
        ENV
        | {
            "PORTAL_BRAND_FILE": str(tmp_path / "brand.json"),
            "PORTAL_SITE_DIR": str(tmp_path),
            "RESEND_API_URL": "https://mail.example.org/v1/",
        }
    )
    assert settings.staff == {"zoe@example.com", "yan@example.com"}
    assert (settings.name, settings.site) == ("Other", tmp_path)
    assert settings.public_url == "http://localhost:8002" and not settings.secure
    assert settings.resend_url == "https://mail.example.org/v1"
    assert "secret" not in repr(settings)
    usual = load(ENV | {"PORTAL_PUBLIC_URL": "https://Portal.example.com:443"})
    assert usual.public_url == "https://portal.example.com" and usual.resend_url is None
    assert usual.api_url is None
    theirs = ENV | {"PORTAL_KIND": "customer", "PORTAL_STAFF_EMAILS": ""}
    customer = load(theirs | {"PORTAL_API_URL": "https://api.example.com/"})
    assert (customer.staff, customer.api_url) == (frozenset(), "https://api.example.com")
    for wrong in ("", "http://api.example.com", "https://api.example.com/v1"):
        with pytest.raises(SettingsError, match="PORTAL_API_URL"):
            load(theirs | {"PORTAL_API_URL": wrong})
    local = load(ENV | {"PORTAL_PUBLIC_URL": "http://[::1]:8002"})
    assert local.public_url == "http://[::1]:8002"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PORTAL_KIND", "both"),
        ("PORTAL_PUBLIC_URL", "http://portal.example.com"),
        ("PORTAL_PUBLIC_URL", "http://localhost.evil.example"),
        ("PORTAL_PUBLIC_URL", "https://portal.example.com/app"),
        ("PORTAL_PUBLIC_URL", "portal.example.com"),
        ("PORTAL_PUBLIC_URL", "https://portal.example.com:port"),
        ("PORTAL_GATEWAY_URL", "http://user:hunter2@gateway:8001"),
        ("PORTAL_GATEWAY_KEY", " "),
        ("PORTAL_STAFF_EMAILS", ""),
        ("PORTAL_STAFF_EMAILS", "zoe"),
        ("RESEND_API_KEY", ""),
        ("PORTAL_EMAIL_FROM", ""),
    ],
)
def test_a_wrong_setting_is_named_without_its_value(name, value):
    with pytest.raises(SettingsError, match=name) as refused:
        load(ENV | {name: value})
    assert "hunter2" not in str(refused.value)


@pytest.mark.parametrize(
    ("host", "counted"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff::1", "2001:db8:1:2::/64"),
        ("testclient", "unknown"),
        (None, "unknown"),
    ],
)
def test_whom_a_request_is_counted_against(host, counted):
    assert network(host) == counted


def test_a_database_of_another_version_is_refused(tmp_path):
    path = str(tmp_path / "portal.db")
    Store(path)
    Store(path)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=9")
    db.close()
    with pytest.raises(ValueError, match="version 9"):
        Store(path)
