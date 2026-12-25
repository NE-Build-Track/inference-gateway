"""What a customer's SDK must get from each endpoint, and pay for it, on the mock network."""

import asyncio
import base64
import io
import struct
import wave
from decimal import Decimal
from typing import Any

import anthropic
import openai
import pytest
import typesafe_sdk
from network import IMAGE_PRICE, MILLIONTH, MINUTE_PRICE, Network
from runner import RATE, picture, spoken_aloud

SMALL = ("small.png", picture("64x64"), "image/png")


def size_of(image: str | None) -> tuple[int, int]:
    raw = base64.b64decode(image or "")
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


async def settled(net: Network, count: int) -> list[Decimal]:
    """What each request was charged, once all of them have ended and nothing is held."""
    for _ in range(100):
        rows = net.rows
        if len(rows) == count and all(r["outcome"] != "running" for r in rows):
            break
        await asyncio.sleep(0.05)
    charges = [Decimal(r["retail_amount"] or 0) for r in net.rows]
    assert len(charges) == count
    assert net.money == (sum(charges), 0)
    return charges


async def images_are_made_and_charged_by_the_image(net: Network) -> None:
    async with net.client() as sdk:
        two = await sdk.images.generate(model="mock-image", prompt="A quay", n=2, size="512x512")
        assert [size_of(i.b64_json) for i in two.data or []] == [(512, 512)] * 2
        # Four detailed pictures are about 17 MB, more than any other answer may be.
        four = await sdk.images.generate(model="mock-image", prompt="A quay [[large]]", n=4)
        assert [size_of(i.b64_json) for i in four.data or []] == [(1024, 1024)] * 4
        linked = await sdk.images.generate(
            model="mock-image", prompt="A quay", response_format="url"
        )
        assert linked.data and linked.data[0].url == "https://images.example/0.png"
        assert {"mock-image", "mock-flux"} <= {m.id async for m in sdk.models.list()}
        assert (await sdk.models.retrieve("mock-image")).id == "mock-image"
    assert await settled(net, 3) == [2 * IMAGE_PRICE, 4 * IMAGE_PRICE, IMAGE_PRICE]


async def pictures_are_edited_and_varied(net: Network) -> None:
    async with net.client() as sdk:
        edited = await sdk.images.edit(
            model="mock-image", image=[SMALL, SMALL], mask=SMALL, prompt="At night", size="256x256"
        )
        assert [size_of(i.b64_json) for i in edited.data or []] == [(256, 256)]
        one = await sdk.images.edit(model="mock-image", image=SMALL, prompt="At night", n=3)
        assert len(one.data or []) == 3
        varied = await sdk.images.create_variation(
            model="mock-image", image=SMALL, n=2, size="256x256"
        )
        assert len(varied.data or []) == 2
    assert await settled(net, 3) == [IMAGE_PRICE, 3 * IMAGE_PRICE, 2 * IMAGE_PRICE]
    assert net.calls == ["/v1/images/edits", "/v1/images/edits", "/v1/images/variations"]


async def a_runner_with_its_own_fields_works(net: Network) -> None:
    async with net.client() as sdk:
        made = await sdk.images.generate(
            model="mock-flux", prompt="A quay", extra_body={"width": 512, "height": 256, "seed": 7}
        )
        assert made.data and size_of(made.data[0].b64_json) == (512, 256)
        with pytest.raises(openai.BadRequestError, match="n must be 1"):
            await sdk.images.generate(model="mock-flux", prompt="A quay", n=2)
    assert await settled(net, 2) == [IMAGE_PRICE, 0]


async def only_images_that_arrive_are_charged(net: Network) -> None:
    async with net.client() as sdk:

        async def make(prompt: str) -> int:
            made = await sdk.images.generate(model="mock-image", prompt=prompt, n=2, size="256x256")
            return len(made.data or [])

        assert await make("[[fewer]]") == 1
        assert await make("[[extra]]") == 3  # One more than asked for, and not charged.
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await make("[[fail]]")
        with pytest.raises(openai.InternalServerError) as empty:
            await make("[[none]]")
        assert empty.value.status_code == 502
        with pytest.raises(openai.APITimeoutError):
            await sdk.with_options(timeout=0.5).images.generate(
                model="mock-image", prompt="[[slow 2]]"
            )
    assert await settled(net, 5) == [IMAGE_PRICE, 2 * IMAGE_PRICE, 0, 0, 0]
    assert net.rows[-1]["outcome"] == "disconnected"


async def what_cant_be_served_is_refused_before_a_job(net: Network) -> None:
    async with net.client() as sdk, net.http() as http:
        for n in (0, 11):
            with pytest.raises(openai.BadRequestError, match="from 1 to 10"):
                await sdk.images.generate(model="mock-image", prompt="A quay", n=n)
            with pytest.raises(openai.BadRequestError, match="from 1 to 10"):
                await sdk.images.edit(model="mock-image", image=SMALL, prompt="A quay", n=n)
        with pytest.raises(openai.BadRequestError, match="aren't streamed"):
            await sdk.images.generate(model="mock-image", prompt="A quay", stream=True)
        with pytest.raises(openai.BadRequestError, match="aren't streamed"):
            await sdk.images.edit(model="mock-image", image=SMALL, prompt="A quay", stream=True)
        with pytest.raises(openai.BadRequestError, match="one model"):
            await sdk.images.edit(image=SMALL, prompt="A quay")
        with pytest.raises(openai.BadRequestError, match="not available on this endpoint"):
            await sdk.images.edit(model="mock-flux", image=SMALL, prompt="A quay")
        big = {"image": ("big.png", bytes(9 * 1024 * 1024), "image/png")}
        fields = {"model": "mock-image", "prompt": "A quay"}
        answer = await http.post("/v1/images/edits", data=fields, files=big)
        assert answer.status_code == 413
    # Two images cost 0.06, so a customer with 0.05 may buy one.
    async with net.client(api_key=net.customer("0.05")) as poor:
        with pytest.raises(openai.RateLimitError) as refused:
            await poor.images.generate(model="mock-image", prompt="A quay", n=2)
        assert refused.value.code == "credit_balance_exhausted"
        await poor.images.generate(model="mock-image", prompt="A quay", size="256x256")
    assert net.calls == ["/v1/images/generations"]
    assert net.rows == []


async def texts_are_embedded(net: Network) -> None:
    async with net.client(strict=False) as sdk:
        # The SDK asks for base64 and decodes it, unless told which form to use.
        texts = ["two words", "and three words", "two words"]
        packed = await sdk.embeddings.create(model="mock-embedding", input=texts, dimensions=8)
        first, second, again = (e.embedding for e in packed.data)
        assert [e.index for e in packed.data] == [0, 1, 2] and len(first) == 8
        assert first == again != second
        plain = await sdk.embeddings.create(
            model="mock-embedding", input=[5, 6, 7], encoding_format="float"
        )
        assert len(plain.data[0].embedding) == 1024
        # 2,000 texts of 1,024 numbers come to 11 MB, more than most answers may be.
        many = await sdk.embeddings.create(model="mock-embedding", input=["word"] * 2000)
        assert len(many.data) == 2000
        with pytest.raises(openai.InternalServerError) as unmeasured:
            await sdk.embeddings.create(model="mock-embedding", input="[[none]]")
        assert unmeasured.value.status_code == 502
        assert "mock-embedding" in {m.id async for m in sdk.models.list()}
    assert await settled(net, 4) == [7 * MILLIONTH, 3 * MILLIONTH, 2000 * MILLIONTH, 0]


async def questions_are_decided(net: Network) -> None:
    dot = "data:image/png;base64," + base64.b64encode(SMALL[1]).decode()
    ask: Any = {"model": "mock-decision"}
    async with net.client() as sdk:
        made = await sdk.decisions.create(
            **ask,
            input="Is the harbour busy?",
            questions=[
                {"type": "predicate", "name": "busy", "instructions": "Is it?"},
                {
                    "type": "choice",
                    "instructions": "Which?",
                    "choices": [{"value": "yes"}, {"value": False}],
                },
                {"type": "score", "instructions": "How?", "levels": [{"label": "a"}]},
                {"type": "predicate", "instructions": "[[refuse]]"},
            ],
        )
        assert [a.type for a in made.answers] == ["predicate", "choice", "score", "refusal"]
        predicate: Any = {"type": "predicate", "instructions": "Is it a boat?"}

        def seen(url: str) -> Any:
            return [{"role": "user", "content": [{"type": "input_image", "image_url": url}]}]

        await sdk.decisions.create(**ask, input=seen(dot), questions=[predicate])
        for link in ("https://images.example/a.png", "/etc/passwd", "data:text/plain;base64,aA=="):
            with pytest.raises(openai.BadRequestError, match="data URL"):
                await sdk.decisions.create(**ask, input=seen(link), questions=[predicate])
        assert "mock-decision" in {m.id async for m in sdk.models.list()}
    charges = await settled(net, 2)
    assert charges[0] == (4 + 4 * 2) * MILLIONTH


async def text_is_spoken_and_charged_by_the_character(net: Network) -> None:
    ask: Any = {"model": "mock-speech", "voice": "alloy"}
    async with net.client() as sdk:
        said = await sdk.audio.speech.create(
            **ask, input="Three héllo words", response_format="wav"
        )
        assert said.response.headers["content-type"] == "audio/wav"
        with wave.open(io.BytesIO(said.content)) as sound:
            assert sound.getnframes() / sound.getframerate() == 0.6  # A fifth of a second a word.
        raw = await sdk.audio.speech.create(**ask, input="word", response_format="pcm", speed=1.5)
        assert len(raw.content) == RATE // 5 * 2
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await sdk.audio.speech.create(**ask, input="[[fail]]", response_format="wav")
        for unusable in ("", "a" * 4097):
            with pytest.raises(openai.BadRequestError, match="1 to 4096 characters"):
                await sdk.audio.speech.create(**ask, input=unusable)
        assert "mock-speech" in {m.id async for m in sdk.models.list()}
    assert await settled(net, 3) == [17 * MILLIONTH, 4 * MILLIONTH, 0]


async def recordings_are_written_down_and_charged_by_the_second(net: Network) -> None:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(spoken_aloud("one two three four five six"))  # 1.2 seconds
    ask: Any = {"model": "mock-whisper", "file": ("said.wav", file.getvalue(), "audio/wav")}
    text = "This is a mock transcript. The recording is 1.2 seconds long."
    async with net.client() as sdk:
        plain = await sdk.audio.transcriptions.create(**ask, language="en", temperature=0)
        assert plain.text == text
        whole = await sdk.audio.transcriptions.create(**ask, response_format="verbose_json")
        assert [(s.start, s.end) for s in whole.segments or []] == [(0, 0.6), (0.6, 1.2)]
        assert (await sdk.audio.transcriptions.create(**ask, response_format="text")) == text
        subtitles = await sdk.audio.transcriptions.create(**ask, response_format="srt")
        assert "00:00:00,600 --> 00:00:01,200\nThe recording is" in subtitles
        assert (await sdk.audio.translations.create(**ask)).text == text
        web = await sdk.audio.translations.create(**ask, response_format="vtt")
        assert web.startswith("WEBVTT")
        with pytest.raises(openai.InternalServerError):
            await sdk.audio.transcriptions.create(**ask, prompt="[[none]]")
        with pytest.raises(openai.BadRequestError, match="aren't streamed"):
            await sdk.audio.transcriptions.create(**ask, stream=True)
    # Part of a second counts as a whole one.
    assert await settled(net, 7) == [2 * MINUTE_PRICE / 60] * 6 + [0]


async def a_voice_call_is_held_and_its_time_is_charged(net: Network) -> None:
    async with net.client() as sdk, sdk.realtime.connect(model="mock-voice") as call:

        async def turn() -> tuple[str, str, bytes]:
            """What it heard and what it said until it ends its answer."""
            heard, said, sound = "", "", b""
            while (event := await asyncio.wait_for(call.recv(), 10)).type != "response.done":
                assert event.type != "error", event
                if event.type == "conversation.item.input_audio_transcription.completed":
                    heard = event.transcript
                elif event.type == "response.output_audio_transcript.delta":
                    said += event.delta
                elif event.type == "response.output_audio.delta":
                    sound += base64.b64decode(event.delta)
            assert event.response.status == "completed" and event.response.usage
            return heard, said, sound

        await call.session.update(session={"type": "realtime", "instructions": "Be brief."})
        item: Any = {"type": "message", "role": "user"}
        typed = {**item, "content": [{"type": "input_text", "text": "Good morning"}]}
        await call.conversation.item.create(item=typed)
        await call.response.create()
        _, said, sound = await turn()
        assert said == "This is a mock voice. I heard: Good morning. I was told: Be brief."
        assert len(sound) == len(said.split()) * RATE // 5 * 2

        # Six words spoken, then silence, in pieces as a microphone gives them.
        spoken = spoken_aloud("one two three four five six") + bytes(RATE)
        for at in range(0, len(spoken), RATE // 5):
            piece = base64.b64encode(spoken[at : at + RATE // 5]).decode()
            await call.input_audio_buffer.append(audio=piece)
        heard, said, _ = await turn()
        assert heard == "1.2 seconds of sound" and heard in said
        assert "mock-voice" in {m.id async for m in sdk.models.list()}
    (paid,) = await settled(net, 1)
    (row,) = net.rows
    assert paid == row["seconds"] * MINUTE_PRICE / 60 and 1 <= row["seconds"] <= 10
    assert (row["outcome"], net.calls) == ("succeeded", ["/v1/realtime"])


async def text_is_moderated_by_the_character(net: Network) -> None:
    async with net.client() as sdk:
        one = await sdk.moderations.create(model="mock-moderation", input="kill")
        assert one.results[0].flagged and one.results[0].categories.violence
        two = await sdk.moderations.create(
            model="mock-moderation", input=[{"type": "text", "text": "héllo"}]
        )
        assert not two.results[0].flagged
        both = await sdk.moderations.create(model="mock-moderation", input=["one", "three"])
        assert len(both.results) == 2
        with pytest.raises(openai.InternalServerError):
            await sdk.moderations.create(model="mock-moderation", input="[[none]]")
        picture_url: Any = [{"type": "image_url", "image_url": {"url": "https://a.example/b"}}]
        for unusable in (picture_url, [], "", ["one", ""]):
            with pytest.raises(openai.BadRequestError, match="list of texts"):
                await sdk.moderations.create(model="mock-moderation", input=unusable)
        with pytest.raises(openai.BadRequestError, match="Name a model"):
            await sdk.moderations.create(input="kill")
        assert "mock-moderation" in {m.id async for m in sdk.models.list()}
    assert await settled(net, 4) == [4 * MILLIONTH, 5 * MILLIONTH, 8 * MILLIONTH, 0]


async def every_sdk_holds_a_conversation(net: Network) -> None:
    said = "Good morning,\nharbour"
    ask: Any = {"model": "mock-chat"}
    talk: Any = [{"role": "user", "content": said}]
    # The mock's tokens are words: three said and two of instructions, then its own.
    text = (
        "**This is a mock model.** It can only repeat what you send:\n\n"
        "> Good morning,\n> harbour\n\nIt was told: *Be brief.*"
    )
    out = len(text.split())
    whole = (5 + out * 2) * MILLIONTH
    async with net.client() as sdk, net.anthropic() as claude:
        first: Any = [{"role": "system", "content": "Be brief."}, *talk]
        chat = await sdk.chat.completions.create(**ask, messages=first)
        assert chat.choices[0].message.content == text and chat.usage
        assert (chat.usage.prompt_tokens, chat.usage.completion_tokens) == (5, out)
        chunks = [
            c async for c in await sdk.chat.completions.create(**ask, messages=first, stream=True)
        ]
        assert "".join(c.choices[0].delta.content or "" for c in chunks) == text
        assert chunks[-1].choices[0].finish_reason == "stop"

        given: Any = {**ask, "input": talk, "instructions": "Be brief."}
        assert (await sdk.responses.create(**given)).output_text == text
        async with sdk.responses.stream(**given) as steps:
            deltas = [e.delta async for e in steps if e.type == "response.output_text.delta"]
            assert "".join(deltas) == text
            assert (await steps.get_final_response()).output_text == text

        told: Any = {**ask, "messages": talk, "system": "Be brief.", "max_tokens": 500}
        (block,) = (await claude.messages.create(**told)).content
        assert block.type == "text" and block.text == text
        async with claude.messages.stream(**told) as stream:
            assert "".join([part async for part in stream.text_stream]) == text
            assert (await stream.get_final_message()).usage.output_tokens == out

        # Cut short, each says why.
        short = await sdk.chat.completions.create(**ask, messages=talk, max_completion_tokens=2)
        assert short.choices[0].finish_reason == "length"
        cut = await sdk.responses.create(**ask, input=said, max_output_tokens=2)
        assert cut.incomplete_details and cut.incomplete_details.reason == "max_output_tokens"
        ended = await claude.messages.create(**ask, messages=talk, max_tokens=2)
        assert ended.stop_reason == "max_tokens"

        wrong: Any = [{"role": "user", "content": "[[fail]]"}]
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await sdk.chat.completions.create(**ask, messages=wrong)
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await sdk.responses.create(**ask, input="[[fail]]")
        with pytest.raises(anthropic.InternalServerError, match="The model failed"):
            await claude.messages.create(**ask, messages=wrong, max_tokens=9)
        assert "mock-chat" in {m.id async for m in sdk.models.list()}
        assert "mock-chat" in {m.id async for m in claude.models.list()}
    assert await settled(net, 12) == [whole] * 6 + [(3 + 2 * 2) * MILLIONTH] * 3 + [0] * 3
    assert [row["outcome"] for row in net.rows[:6]] == ["succeeded"] * 6


async def a_state_is_judged(net: Network) -> None:
    async with net.typesafe("mock-systemone") as sdk:
        judged = await sdk.system_one(
            state="The parcel arrived damaged",
            questions={
                "help": typesafe_sdk.Noul(instructions="Needs help?"),
                "team": typesafe_sdk.Choice(criteria={"returns": None, "sales": "New orders"}),
                "mood": typesafe_sdk.Score(criteria=["calm", "cross"]),
            },
        )
        assert judged.nouls["help"].noul == 0.9 and judged.choices["team"].choice == "returns"
        assert judged.scores["mood"].legend == {0: "calm", 1: "cross"}
        assert round(judged.scores["mood"].score, 3) == 0.333
        assert judged.usage.input_tokens and "mock-systemone" in {
            m.name for m in (await sdk.models.list()).models
        }
        with pytest.raises(typesafe_sdk.TypeSafeInternalServerError):
            await sdk.system_one(
                state="[[fail]]", questions={"help": typesafe_sdk.Noul(instructions="Help?")}
            )
    charges = await settled(net, 2)
    assert charges == [judged.usage.input_tokens * MILLIONTH, 0]


async def older_completions_work(net: Network) -> None:
    ask: Any = {"model": "mock-text", "prompt": "How is the harbour"}
    async with net.client(strict=False) as sdk:
        whole = await sdk.completions.create(**ask)
        assert whole.choices[0].text == " All is well"
        plain = [e async for e in await sdk.completions.create(**ask, stream=True)]
        assert "".join(e.choices[0].text for e in plain) == " All is well"
        assert all(e.usage is None for e in plain)  # It asked for none, so it sees none.
        counted = [
            e
            async for e in await sdk.completions.create(
                **ask, stream=True, stream_options={"include_usage": True}
            )
        ]
        assert [e.usage.total_tokens for e in counted if e.usage] == [7]
        async for _ in await sdk.completions.create(
            model="mock-text", prompt="[[slow 1]] please", stream=True
        ):
            break  # A client that leaves after one word.
        with pytest.raises(openai.InternalServerError, match="The model failed"):
            await sdk.completions.create(model="mock-text", prompt="[[fail]]")
        assert "mock-text" not in {m.id async for m in sdk.models.list()}
    full = (4 + 3 * 2) * MILLIONTH
    charges = await settled(net, 5)
    assert charges[:3] == [full] * 3 and charges[4] == 0
    assert charges[3] in {(3 + n * 2) * MILLIONTH for n in (1, 2)}
    assert [row["outcome"] for row in net.rows[:4]] == ["succeeded"] * 3 + ["disconnected"]


async def conversations_are_compacted_and_counted(net: Network) -> None:
    async with net.client() as sdk, net.anthropic() as claude:
        short = await sdk.responses.compact(model="mock-text", input="a long story")
        assert short.output[0].type == "compaction"
        counted = await sdk.responses.input_tokens.count(model="mock-text", input="a long story")
        assert counted.input_tokens == 3
        message: Any = [{"role": "user", "content": "a long story"}]
        assert (
            await claude.messages.count_tokens(model="mock-text", messages=message)
        ).input_tokens == 3
        assert (
            await claude.beta.messages.count_tokens(model="mock-text", messages=message)
        ).input_tokens == 3
        for call in (sdk.responses.compact, sdk.responses.input_tokens.count):
            with pytest.raises(openai.BadRequestError, match="doesn't store responses"):
                await call(model="mock-text", previous_response_id="resp_1")
        with pytest.raises(openai.BadRequestError, match="isn't streamed"):
            await sdk.responses.compact(
                model="mock-text", input="a story", extra_body={"stream": True}
            )
    # Compaction is charged like a response. Counting is free.
    assert await settled(net, 4) == [(3 + 2 * 2) * MILLIONTH, 0, 0, 0]
    assert all(row["billing_status"] == "charged" for row in net.rows)


CHECKS = [
    every_sdk_holds_a_conversation,
    a_state_is_judged,
    texts_are_embedded,
    questions_are_decided,
    text_is_moderated_by_the_character,
    text_is_spoken_and_charged_by_the_character,
    recordings_are_written_down_and_charged_by_the_second,
    a_voice_call_is_held_and_its_time_is_charged,
    older_completions_work,
    conversations_are_compacted_and_counted,
    images_are_made_and_charged_by_the_image,
    pictures_are_edited_and_varied,
    a_runner_with_its_own_fields_works,
    only_images_that_arrive_are_charged,
    what_cant_be_served_is_refused_before_a_job,
]
