"""Every check of `live-runner/mock`, without Docker. `make test-mock` adds livepeer/node."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "live-runner/mock"))

from checks import CHECKS  # noqa: E402
from network import network  # noqa: E402


@pytest.mark.parametrize("check", CHECKS, ids=lambda check: check.__name__)
async def test_on_the_mock_network(check, tmp_path):
    async with network(tmp_path) as net:
        await check(net)
