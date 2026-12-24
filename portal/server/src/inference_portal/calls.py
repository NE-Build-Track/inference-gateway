"""Every call a browser can make to the gateway's private port. Anything else stops at the portal.

The browser sees a call under `/api`. A customer's calls name no customer: the portal puts in the
one who is signed in, so there is nothing in a request to change into somebody else's.
"""

from dataclasses import dataclass

from inference_portal.settings import Kind


@dataclass(frozen=True)
class Call:
    method: str
    path: str
    gateway: str
    public: bool = False


def _staff(method: str, path: str) -> Call:
    return Call(method, "/api" + path, "/admin" + path)


def _customer(method: str, path: str) -> Call:
    return Call(method, "/api" + path, "/portal/users/{user_id}" + path)


PRICES = Call("GET", "/api/prices", "/portal/prices", public=True)
CALLS: dict[Kind, tuple[Call, ...]] = {
    "staff": (
        _staff("GET", "/users"),
        _staff("POST", "/users"),
        _staff("GET", "/users/{user_id}"),
        _staff("PATCH", "/users/{user_id}"),
        _staff("GET", "/users/{user_id}/credits"),
        _staff("POST", "/users/{user_id}/credits"),
        _staff("GET", "/users/{user_id}/keys"),
        _staff("POST", "/users/{user_id}/keys"),
        _staff("POST", "/keys/{key_id}/rotate"),
        _staff("POST", "/keys/{key_id}/revoke"),
        _staff("GET", "/prices"),
        _staff("POST", "/prices"),
        _staff("POST", "/prices/{version}/retire"),
        _staff("GET", "/requests"),
        _staff("GET", "/requests/{request_id}"),
        _staff("POST", "/requests/{request_id}/adjustments"),
        _staff("POST", "/requests/{request_id}/reconcile"),
        _staff("GET", "/totals"),
        _staff("GET", "/usage"),
        _staff("GET", "/costs"),
        _staff("GET", "/wholesale"),
        _staff("GET", "/audit"),
        _staff("GET", "/allowance"),
        _staff("POST", "/allowance/additions"),
        _staff("GET", "/runners"),
    ),
    "customer": (
        _customer("GET", "/balance"),
        _customer("GET", "/credits"),
        _customer("GET", "/requests"),
        _customer("GET", "/totals"),
        _customer("GET", "/usage"),
        _customer("GET", "/costs"),
        _customer("GET", "/keys"),
        _customer("POST", "/keys"),
        _customer("POST", "/keys/{key_id}/rotate"),
        _customer("POST", "/keys/{key_id}/revoke"),
        Call("GET", "/api/playground/models", "/portal/models"),
        PRICES,
    ),
}
