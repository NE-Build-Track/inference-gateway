"""Runner fixtures: discovery metadata in the format runners publish, and an allotted actor."""

import json
from decimal import Decimal

from livepeer_builder import ClearinghouseApi

from inference_gateway.adapters.runner_metadata import PROFILES
from inference_gateway.config import LivepeerSettings
from inference_gateway.runtime import allot_actor

REVISION = "sha256:" + "a" * 64
# What a chat runner serving every validated and native chat surface declares.
CHAT = ("chat_completions", "responses", "messages")


async def allot(engine: ClearinghouseApi, actor_id: str = "shared-application") -> None:
    """Allots a test actor of the tenant `default`, as the live composition root allots its own.

    Builder Core pays each actor from its own allocation (its D82): an actor without one fails
    `not_provisioned` before any runner is called.
    """
    await allot_actor(engine, LivepeerSettings(actor_id=actor_id, allotment_usd=Decimal(5)))


def runner_metadata(
    model: str = "m", endpoints: tuple[str, ...] = ("chat_completions",), **extra: object
) -> str:
    """A runner's `Metadata`: a compact `inference_contract: 1` record."""
    value: dict[str, object] = {
        "inference_contract": 1,
        "model_name": model,
        "runtime": {"name": "vllm", "image": "vllm/vllm-openai@sha256:" + "b" * 64},
        "deployment_revision": REVISION,
        "endpoints": {name: PROFILES[name] for name in endpoints},
        "limits": {"context_tokens": 4096},
        "admission": "candidate",
        **extra,
    }
    return json.dumps(value, separators=(",", ":"))


def new_format_metadata(model: str = "m") -> str:
    """The live runner standard's record, which the gateway ignores (decided 17 December 2026)."""
    return json.dumps(
        {
            "runner_contract": 1,
            "deployment_revision": REVISION,
            "model": {"name": model, "source": f"hf:test/{model}"},
            "endpoints": {"chat_completions": {"profile": "openai.chat.v2"}},
        }
    )
