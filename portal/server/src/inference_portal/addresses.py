"""Email addresses, in the one form in which the gateway keeps them, and network addresses."""

import ipaddress
import re

EMAIL = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(\.[a-z0-9-]+)+")


def email_address(text: str) -> str:
    """ASCII only, and checked before the case is changed: some other letters turn into ASCII ones,
    so two people's addresses could become the same."""
    address = text.strip()
    if address.isascii() and len(address) <= 254 and EMAIL.fullmatch(address.lower()):
        return address.lower()
    raise ValueError("Give one email address, such as ann@example.com")


def network(host: str | None) -> str:
    """Who to count a request against. One IPv6 customer has a whole /64 to send from."""
    try:
        found = ipaddress.ip_address(host or "")
    except ValueError:
        return "unknown"
    if isinstance(found, ipaddress.IPv6Address):
        if found.ipv4_mapped:
            return str(found.ipv4_mapped)
        return str(ipaddress.ip_network((found, 64), strict=False))
    return str(found)
