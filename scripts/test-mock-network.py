"""Run every endpoint check against mock models behind a real livepeer/node, paying nothing.

Needs Docker on Linux and the `inference-node` and `inference-discovery` images, which
`scripts/build-images.sh signer discovery` builds.
"""

import asyncio
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "live-runner/mock"))

from checks import CHECKS  # noqa: E402
from network import network  # noqa: E402


async def run(check: Callable[..., Awaitable[None]]) -> None:
    with tempfile.TemporaryDirectory() as directory:
        async with network(Path(directory), node=True) as net:
            await check(net)


async def report(name: str) -> bool:
    """One check in its own process: Builder Core sets up one database at a time."""
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, __file__, name),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    output, _ = await process.communicate()
    passed = process.returncode == 0
    print(("passed " if passed else "FAILED ") + name)
    if not passed:
        print(output.decode()[-3000:])
    return passed


async def everything() -> bool:
    passed = await asyncio.gather(*(report(check.__name__) for check in CHECKS))
    print(f"{sum(passed)} of {len(passed)} checks passed through livepeer/node")
    return all(passed)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        asyncio.run(run(next(c for c in CHECKS if c.__name__ == sys.argv[1])))
    elif not asyncio.run(everything()):
        sys.exit(1)
