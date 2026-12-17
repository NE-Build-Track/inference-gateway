"""Live acceptance with the official OpenAI, Anthropic and TypeSafe SDKs against a running gateway.

Every case is a paid request unless it says `free`. SDK retries are off, so nothing is paid twice.
Prints case names, token counts and error types; never prompts, answers or keys.

    uv run python scripts/test-live-sdks.py --run --key-file KEY \\
      --openai MODEL --anthropic MODEL --typesafe MODEL

Leave a model out to skip its SDK. Add `--no-responses` for an OpenAI model without Responses.
"""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI, BadRequestError
from typesafe_sdk import AsyncTypeSafeClient, Noul, RetryPolicy

SAY = "Reply with the single word: hello"
WEATHER = "Use the weather tool to get the weather in Boston."
REPORT = "Boston is sunny, 21 degrees Celsius."
SCHEMA = {
    "type": "object",
    "properties": {"city": {"type": "string"}},
    "required": ["city"],
    "additionalProperties": False,
}
CHAT_TOOL = {
    "type": "function",
    "function": {"name": "weather", "description": "Get current weather", "parameters": SCHEMA},
}
ROOM = 1024  # a reasoning model spends part of this before it answers
Case = tuple[str, Callable[[], Awaitable[str]]]


def same(city: str) -> None:
    assert "boston" in json.loads(city)["city"].lower(), "the tool got another city"


def counts(read: int, written: int) -> str:
    assert read > 0 and written > 0, "no token usage"
    return f"{read} in, {written} out"


def openai_cases(client: AsyncOpenAI, model: str, responses: bool) -> list[Case]:
    chat = client.chat.completions

    def ask(text: str) -> list[dict]:
        return [{"role": "user", "content": text}]

    async def listed() -> str:
        names = {m.id for m in (await client.models.list()).data}
        assert model in names, "not in the OpenAI model list"
        return "listed"

    async def text() -> str:
        result = await chat.create(model=model, messages=ask(SAY), max_tokens=ROOM)
        assert "hello" in (result.choices[0].message.content or "").lower(), "wrong answer"
        return counts(result.usage.prompt_tokens, result.usage.completion_tokens)

    async def stream(**options) -> tuple[str, list]:
        result = await chat.create(
            model=model, messages=ask(SAY), max_tokens=ROOM, stream=True, **options
        )
        chunks = [chunk async for chunk in result]
        answer = "".join(c.choices[0].delta.content or "" for c in chunks if c.choices)
        assert "hello" in answer.lower(), "wrong answer"
        assert any(c.choices and c.choices[0].finish_reason for c in chunks), "no finish reason"
        return answer, [c.usage for c in chunks if c.usage]

    async def hidden() -> str:
        _, usage = await stream()
        assert not usage, "usage reached a client that didn't ask"
        return "no usage shown"

    async def shown() -> str:
        _, usage = await stream(stream_options={"include_usage": True})
        assert usage, "usage was asked for and didn't come"
        return counts(usage[-1].prompt_tokens, usage[-1].completion_tokens)

    async def tools() -> str:
        options = {"model": model, "tools": [CHAT_TOOL], "max_tokens": ROOM}
        first = await chat.create(messages=ask(WEATHER), **options)
        message = first.choices[0].message
        assert message.tool_calls and message.tool_calls[0].function.name == "weather", "no call"
        call = message.tool_calls[0]
        same(call.function.arguments)
        history = [
            *ask(WEATHER),
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {"name": "weather", "arguments": call.function.arguments},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": call.id, "content": REPORT},
        ]
        last = await chat.create(messages=history, **options)
        assert "21" in (last.choices[0].message.content or ""), "the tool's answer wasn't used"
        return counts(last.usage.prompt_tokens, last.usage.completion_tokens)

    async def respond() -> str:
        result = await client.responses.create(model=model, input=SAY, max_output_tokens=ROOM)
        assert "hello" in result.output_text.lower(), "wrong answer"
        return counts(result.usage.input_tokens, result.usage.output_tokens)

    async def respond_stream() -> str:
        events = [
            event
            async for event in await client.responses.create(
                model=model, input=SAY, max_output_tokens=ROOM, stream=True
            )
        ]
        assert events[-1].type == "response.completed", events[-1].type
        usage = events[-1].response.usage
        return counts(usage.input_tokens, usage.output_tokens)

    async def never_stored() -> str:
        result = await client.responses.create(
            model=model, input=SAY, max_output_tokens=ROOM, store=True
        )
        assert getattr(result, "store", None) is not True, "the runner says it stored the response"
        return f"store: {getattr(result, 'store', None)}"

    async def follow_up() -> str:
        try:
            await client.responses.create(model=model, input=SAY, previous_response_id="resp_x")
        except BadRequestError as refused:
            assert "whole conversation" in str(refused.body), "refused without saying why"
            return "refused"
        raise AssertionError("a follow-up on a stored response was accepted")

    cases: list[Case] = [
        ("openai/models (free)", listed),
        ("openai/chat", text),
        ("openai/chat stream, usage not asked for", hidden),
        ("openai/chat stream, usage asked for", shown),
        ("openai/chat tool call and result", tools),
    ]
    if responses:
        cases += [
            ("openai/responses", respond),
            ("openai/responses stream", respond_stream),
            ("openai/responses with store=True", never_stored),
            ("openai/responses previous_response_id (free)", follow_up),
        ]
    else:
        cases = cases[1:]  # The OpenAI list names only models that serve both endpoints.
    return cases


def anthropic_cases(client: AsyncAnthropic, model: str) -> list[Case]:
    def ask(text: str) -> list[dict]:
        return [{"role": "user", "content": text}]

    def words(message) -> str:
        return "".join(b.text for b in message.content if b.type == "text").lower()

    async def listed() -> str:
        names = {m.id for m in (await client.models.list()).data}
        assert model in names, "not in the Anthropic model list"
        return "listed"

    async def text() -> str:
        result = await client.messages.create(model=model, messages=ask(SAY), max_tokens=ROOM)
        assert "hello" in words(result), "wrong answer"
        return counts(result.usage.input_tokens, result.usage.output_tokens)

    async def stream() -> str:
        async with client.messages.stream(
            model=model, messages=ask(SAY), max_tokens=ROOM
        ) as events:
            result = await events.get_final_message()
        assert "hello" in words(result) and result.stop_reason == "end_turn", "wrong answer"
        return counts(result.usage.input_tokens, result.usage.output_tokens)

    async def beta() -> str:
        result = await client.beta.messages.create(model=model, messages=ask(SAY), max_tokens=ROOM)
        return counts(result.usage.input_tokens, result.usage.output_tokens)

    async def tools() -> str:
        tool = {"name": "weather", "description": "Get current weather", "input_schema": SCHEMA}
        options = {"model": model, "tools": [tool], "max_tokens": ROOM}
        first = await client.messages.create(messages=ask(WEATHER), **options)
        calls = [b for b in first.content if b.type == "tool_use"]
        assert calls and calls[0].name == "weather", "no call"
        same(json.dumps(calls[0].input))
        used = calls[0].model_dump(include={"type", "id", "name", "input"})
        result = {"type": "tool_result", "tool_use_id": calls[0].id, "content": REPORT}
        history = [
            *ask(WEATHER),
            {"role": "assistant", "content": [used]},
            {"role": "user", "content": [result]},
        ]
        last = await client.messages.create(messages=history, **options)
        assert "21" in words(last), "the tool's answer wasn't used"
        return counts(last.usage.input_tokens, last.usage.output_tokens)

    return [
        ("anthropic/models (free)", listed),
        ("anthropic/messages", text),
        ("anthropic/messages stream", stream),
        ("anthropic/beta messages", beta),
        ("anthropic/tool call and result", tools),
    ]


def typesafe_cases(client: AsyncTypeSafeClient, model: str) -> list[Case]:
    question = {"damaged": Noul(instructions="Does the customer say the parcel is damaged?")}

    async def listed() -> str:
        assert model in {m.name for m in (await client.models.list()).models}, "not listed"
        return "listed"

    async def probability(state: str) -> float:
        result = await client.system_one(state=state, questions=question)
        assert result.usage.input_tokens > 0, "no token usage"
        return result.nouls["damaged"].noul

    async def decides() -> str:
        yes = await probability("The box arrived crushed and the vase inside is broken.")
        no = await probability("Everything arrived in perfect condition, thank you.")
        assert yes > 0.5 > no, f"damaged {yes:.2f}, undamaged {no:.2f}"
        return f"damaged {yes:.2f}, undamaged {no:.2f}"

    return [("typesafe/models (free)", listed), ("typesafe/two decisions", decides)]


async def run(options: argparse.Namespace) -> int:
    key = options.key
    root = options.url.rstrip("/")
    openai = AsyncOpenAI(api_key=key, base_url=root + "/v1", max_retries=0, timeout=310)
    anthropic = AsyncAnthropic(api_key=key, base_url=root, max_retries=0, timeout=310)
    typesafe = AsyncTypeSafeClient(
        api_key=key,
        base_url=root,
        model=options.typesafe or "unused",
        retry=RetryPolicy(max_retries=0),
        compression=False,
        timeout=310,
    )
    failed = 0
    async with openai, anthropic, typesafe:
        cases: list[Case] = []
        if options.openai:
            cases += openai_cases(openai, options.openai, not options.no_responses)
        if options.anthropic:
            cases += anthropic_cases(anthropic, options.anthropic)
        if options.typesafe:
            cases += typesafe_cases(typesafe, options.typesafe)
        for name, case in cases:
            started = time.monotonic()
            try:
                outcome, detail = "PASS", await case()
            except AssertionError as exc:
                outcome, detail = "FAIL", str(exc)
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                outcome, detail = "FAIL", f"{type(exc).__name__} status={status}"
            failed += outcome == "FAIL"
            print(f"{outcome} {name}: {detail} ({time.monotonic() - started:.1f}s)", flush=True)
    print(f"{len(cases) - failed} of {len(cases)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--run", action="store_true", help="Send paid requests")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--key-file")
    parser.add_argument("--openai", metavar="MODEL")
    parser.add_argument("--no-responses", action="store_true")
    parser.add_argument("--anthropic", metavar="MODEL")
    parser.add_argument("--typesafe", metavar="MODEL")
    given = parser.parse_args()
    if not given.run:
        parser.error("Use --run to send paid requests")
    if not (given.openai or given.anthropic or given.typesafe):
        parser.error("Name at least one model")
    given.key = Path(given.key_file).read_text().strip() if given.key_file else "local"
    sys.exit(asyncio.run(run(given)))
