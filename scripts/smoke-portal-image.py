"""Start the built portal image as each portal, without a gateway, and look at what it serves.

Usage: smoke-portal-image.py [IMAGE], defaulting to inference-portal:local.
"""

import subprocess
import sys
import time
import urllib.error
import urllib.request
from uuid import uuid4

SETTINGS = {
    "PORTAL_PUBLIC_URL": "http://localhost:8080",
    "PORTAL_GATEWAY_URL": "http://127.0.0.1:9",
    "PORTAL_GATEWAY_KEY": "none",
    "PORTAL_EMAIL_FROM": "codes@example.com",
    "RESEND_API_KEY": "none",
}
KINDS = {
    "staff": {"PORTAL_STAFF_EMAILS": "zoe@example.com"},
    "customer": {
        "PORTAL_API_URL": "https://api.example.com",
        "PORTAL_GATEWAY_API_URL": "http://127.0.0.1:9",
    },
}
# What each answers for these pages. Without a gateway there are no prices to show.
ANSWERS = {
    "staff": {"/": 200, "/healthz": 200, "/sitemap.xml": 404},
    "customer": {"/": 200, "/healthz": 200, "/sitemap.xml": 200, "/models": 503},
}


def get(address: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(address, timeout=5) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


def check(image: str, kind: str) -> str:
    name = f"portal-smoke-{uuid4().hex[:12]}"
    settings = SETTINGS | KINDS[kind] | {"PORTAL_KIND": kind}
    limits = ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL"]
    limits += ["--security-opt", "no-new-privileges:true", "--publish", "127.0.0.1::8080"]
    given = [part for item in settings.items() for part in ("--env", "=".join(item))]
    start = ["docker", "run", "--detach", "--name", name, *limits, *given, image]
    try:
        subprocess.run(start, check=True, capture_output=True)
        port = subprocess.check_output(["docker", "port", name, "8080/tcp"], text=True).strip()
        base = f"http://{port}"
        for attempt in range(100):
            try:
                get(base + "/healthz")
                break
            except OSError:
                if attempt == 99:
                    raise
                time.sleep(0.1)
        found = {path: get(base + path)[0] for path in ANSWERS[kind]}
        assert found == ANSWERS[kind], f"{kind}: {found}"
        return get(base + "/")[1]
    finally:
        subprocess.run(["docker", "rm", "--force", "--volumes", name], capture_output=True)


def main() -> None:
    image = sys.argv[1] if len(sys.argv) > 1 else "inference-portal:local"
    pages = {kind: check(image, kind) for kind in KINDS}
    assert pages["staff"] != pages["customer"], "Both portals serve the same site"
    print(f"Portal smoke passed for {image}: each portal serves its own site")


if __name__ == "__main__":
    main()
