"""Inviting a customer: an email with a link that holds no secret."""

import pytest
from stand_ins import serving
from starlette.responses import JSONResponse


@pytest.fixture
def zoe(staff):
    return staff.signed_in("zoe@example.com")


def test_an_invited_customer_can_sign_in(portals, office, resend):
    customers = portals("customer")
    staff = portals("staff", customer_url=customers.settings.public_url)
    browser = staff.signed_in("zoe@example.com")
    assert browser.post(f"/api/users/{office.ann.id}/invitation").json() == {"ok": True}
    email = resend.wait(2)
    link = customers.settings.public_url
    assert (email["to"], email["subject"]) == ([office.ann.email], "Your Relaywell account")
    assert f"\n{link}\n" in email["text"] and f'<a href="{link}">{link}</a>' in email["html"]
    # Nothing in it tells who was invited, or could let somebody else in.
    assert office.ann.id not in str(email) and office.ann.name not in email["text"]
    assert customers.signed_in(office.ann.email).get("/api/session").json()["name"] == "Ann"


def test_an_invitation_can_be_sent_again(zoe, office, resend, caplog):
    for _ in range(2):
        assert zoe.post(f"/api/users/{office.ann.id}/invitation").status_code == 200
    # The log says who was invited by ID, and never by address.
    assert caplog.text.count("invitation_sent") == 2 and office.ann.id in caplog.text
    assert office.ann.email not in caplog.text
    assert [email["to"] for email in resend.sent[1:]] == [[office.ann.email]] * 2


def test_only_staff_can_invite(staff, customers, office, resend):
    path = f"/api/users/{office.bob.id}/invitation"
    assert staff.browser().post(path).status_code == 401
    ann = customers.signed_in(office.ann.email)
    assert ann.post(path).status_code in (404, 405)
    elsewhere = staff.signed_in("zoe@example.com").post(path, headers={"Origin": "https://x.com"})
    assert elsewhere.status_code == 403
    assert all(email["to"] != [office.bob.email] for email in resend.sent)


def test_who_cannot_sign_in_is_not_invited(zoe, office, resend):
    nameless = office.ledger.create_user("Nobody")
    office.ledger.update_user(office.ann.id, disabled=True)
    for user, status in ((nameless, 409), (office.ann.id, 409), ("usr_none", 404), ("..", 404)):
        answer = zoe.post(f"/api/users/{user.replace('.', '%2E')}/invitation")
        assert answer.status_code == status, user
    assert len(resend.sent) == 1  # Zoe's own code.


def test_without_the_customers_address_nothing_is_sent(portals, office, resend):
    browser = portals("staff", customer_url=None).signed_in("zoe@example.com")
    answer = browser.post(f"/api/users/{office.ann.id}/invitation")
    assert answer.status_code == 409 and "PORTAL_CUSTOMER_URL" in answer.text
    assert len(resend.sent) == 1


def test_a_failed_invitation_is_told_and_logged_without_the_address(zoe, office, resend, caplog):
    resend.status = 500
    answer = zoe.post(f"/api/users/{office.ann.id}/invitation")
    assert answer.status_code == 502 and "couldn't be sent" in answer.text
    assert "email_failed" in caplog.text and office.ann.email not in caplog.text + answer.text


def test_trouble_at_the_gateway_is_not_an_unknown_user(portals, office, resend, caplog):
    with serving(JSONResponse({"error": {"message": "busy"}}, 503)) as port:
        browser = portals("staff", gateway_url=f"http://127.0.0.1:{port}").signed_in(
            "zoe@example.com"
        )
        answer = browser.post(f"/api/users/{office.ann.id}/invitation")
    assert answer.status_code == 502 and "gateway isn't answering" in answer.text
    assert "answered 503" in caplog.text and len(resend.sent) == 1
