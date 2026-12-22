"""Live acceptance of /v1/realtime with the OpenAI SDK, against a running gateway.

It holds one short paid session: text, speech, a tool, and an unknown event. Prints case names and
timings; never keys or what was said.

    uv run python scripts/test-live-realtime.py --run --key-file KEY --model MODEL \\
      --audio SPEECH.wav

`--beta` uses the SDK's older client. For an older SDK release, start it with
`uv run --no-project --with openai==1.76.0 --with websockets python`.
SPEECH.wav is mono PCM16 with someone speaking, and `--hears` a word the transcript must hold.
"""

import argparse
import array
import asyncio
import base64
import json
import sys
import time
import wave
from pathlib import Path

import openai
from openai import AsyncOpenAI

RATE = 24000


def speech(path: str) -> array.array:
    """The recording at the protocol's 24 kHz, by nearest sample: enough for a check."""
    with wave.open(path) as recording:
        if recording.getnchannels() != 1 or recording.getsampwidth() != 2:
            raise SystemExit("--audio must be mono PCM16")
        rate = recording.getframerate()
        samples = array.array("h", recording.readframes(recording.getnframes()))
    count = len(samples) * RATE // rate
    return array.array(
        "h", (samples[min(len(samples) - 1, i * rate // RATE)] for i in range(count))
    )


async def run(options: argparse.Namespace, sound: array.array | None) -> int:
    results: list[bool] = []

    def result(name: str, passed: bool, detail: str = "") -> None:
        results.append(passed)
        print(f"{'PASS' if passed else 'FAIL'} {name} {detail}".rstrip(), flush=True)

    root = options.url.rstrip("/")
    client = AsyncOpenAI(
        api_key=options.key,
        base_url=root + "/v1",
        websocket_base_url=root.replace("http", "ws", 1) + "/v1",
        max_retries=0,
    )
    realtime = client.beta.realtime if options.beta else client.realtime
    audio = "response.audio" if options.beta else "response.output_audio"
    print(f"openai {openai.__version__}, {'beta' if options.beta else 'current'} dialect")
    started = time.monotonic()
    async with client, realtime.connect(model=options.model) as connection:

        async def until(*kinds: str, seconds: float = 45) -> list:
            events = []
            async with asyncio.timeout(seconds):
                while not events or events[-1].type not in {*kinds, "error"}:
                    events.append(await connection.recv())
            return events

        async def turn(item: dict) -> list:
            await connection.conversation.item.create(item=item)
            await connection.response.create()
            return await until("response.done")

        def words(events: list) -> str:
            kind = audio + "_transcript.delta"
            return "".join(e.delta for e in events if e.type == kind).lower()

        def said(text: str) -> dict:
            content = [{"type": "input_text", "text": text}]
            return {"type": "message", "role": "user", "content": content}

        opened = await until("session.created")
        wait = f"{time.monotonic() - started:.2f}s"
        result("session.created", opened[-1].type == "session.created", wait)

        tool = {
            "type": "function",
            "name": "weather",
            "description": "Get the weather in a city",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        }
        session = {"instructions": "Answer in one short sentence.", "tools": [tool]}
        session |= {"modalities": ["audio", "text"]} if options.beta else {"type": "realtime"}
        await connection.session.update(session=session)
        result("session.update", (await until("session.updated"))[-1].type == "session.updated")

        events = await turn(said("What is the capital of France?"))
        spoken = sum(len(base64.b64decode(e.delta)) for e in events if e.type == audio + ".delta")
        detail = f"{spoken / 2 / RATE:.1f}s of speech"
        result("text in, speech out", spoken > 0 and "paris" in words(events), detail)

        events = await turn(said("Use the weather tool for Boston."))
        calls = [e for e in events if e.type == "response.function_call_arguments.done"]
        called = bool(calls) and "boston" in json.loads(calls[0].arguments)["city"].lower()
        result("tool call", called)
        if calls:
            output = {"type": "function_call_output", "call_id": calls[0].call_id}
            answer = words(await turn({**output, "output": "sunny, 21 degrees"}))
            result("tool result used", "sunny" in answer or "21" in answer)

        if sound is not None:

            async def microphone() -> None:
                step = RATE // 10
                for first in range(0, len(sound) + 25 * step, step):
                    frame = sound[first : first + step] or array.array("h", bytes(2 * step))
                    encoded = base64.b64encode(frame.tobytes()).decode()
                    await connection.input_audio_buffer.append(audio=encoded)
                    await asyncio.sleep(0.1)

            speaking = asyncio.create_task(microphone())
            # The answer may come before the recording ends. A pause in it can also start an answer
            # that the next words cancel, so wait for one that was completed.
            events = await until("response.done")
            while events[-1].type != "error" and events[-1].response.status == "cancelled":
                events += await until("response.done")
            await speaking
            if events[-1].type == "error":
                print(f"  the runner's error: {events[-1].error.code}")
            kind = "conversation.item.input_audio_transcription.completed"
            heard = " ".join(e.transcript for e in events if e.type == kind).lower()
            kinds = {e.type for e in events}
            result("turn detection", "input_audio_buffer.speech_started" in kinds)
            result("speech in, transcribed", options.hears.lower() in heard and bool(heard))
            result("speech answered", audio + ".delta" in kinds)

        await connection.send({"type": "nonsense"})
        result("an unknown event is an error", (await until("error"))[-1].type == "error")
    print(f"{sum(results)} of {len(results)} passed in {time.monotonic() - started:.0f}s")
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--run", action="store_true", help="Hold a paid session")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--key-file")
    parser.add_argument("--model", required=True)
    parser.add_argument("--audio")
    parser.add_argument("--hears", default="")
    parser.add_argument("--beta", action="store_true")
    given = parser.parse_args()
    if not given.run:
        parser.error("Use --run to hold a paid session")
    given.key = Path(given.key_file).read_text().strip() if given.key_file else "local"
    sys.exit(asyncio.run(run(given, speech(given.audio) if given.audio else None)))
