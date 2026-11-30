"""The chat model's tool loop: streaming a round, running its generate_* / create_* calls."""

import json
import logging
import re
from collections.abc import Mapping
from typing import TypedDict

from web.chat.calls import ChatCall
from web.chat.catalogue import auto_ratio, model_info
from web.chat.constants import (
    CHAT_ROUND_SECONDS,
    MAX_TOOL_ROUNDS,
)
from web.chat.edit_tools import (
    TOOLS_DELETE_CHARACTER,
    TOOLS_DELETE_INSTRUCTION,
    TOOLS_LIST_CHARACTERS,
    TOOLS_LIST_INSTRUCTIONS,
    TOOLS_UPDATE_CHARACTER,
    TOOLS_UPDATE_INSTRUCTION,
)
from web.chat.errors import (
    ModelNotSelectedError,
)
from web.chat.generation import (
    is_moderation_error,
)
from web.chat.tools import (
    AUDIO_TOOL_RESULT,
    IMAGE_TOOL_RESULT,
    TOOLS_AUDIO,
    TOOLS_CREATE_CHARACTER,
    TOOLS_CREATE_INSTRUCTION,
    TOOLS_IMAGE,
    TOOLS_VIDEO,
    VIDEO_TOOL_RESULT,
    with_character_arg,
)
from web.chat.turn_edit_tools import EditTurn
from web.chat.turn_generation import ImageSpec, VideoSpec
from web.core import request_log
from web.core.metadata.models import Character
from web.jsonutil import loads
from web.providers import StreamOptions, openrouter, stream_chat
from web.types import ChatChunk, JsonValue, ToolCallDelta

log = logging.getLogger(__name__)

_FIRST_LAST_FRAMES = 2  # first+last-frame models take the two most recent images
_NO_REFS_IGNORED = (
    "source_image 'no_references' was ignored: the user didn't ask for no reference images, so the "
    "characters' and chat images were sent."
)
# The user's own words for "send no reference images"
_ASKS_NO_REFS = re.compile(
    r"\b(?:no|without|skip)\s+(?:(?:any|more|the|input)\s+)*(?:refs?|references?)\b"
    r"|\b(?:don'?t|do not)\s+(?:use|send|include)\b[^.!?\n]{0,25}\b(?:refs?|references?)\b"
    r"|\b(?:text|prompt)[ -](?:only|alone)\b|\bsend (?:none|nothing)\b",
    re.IGNORECASE,
)


def _no_refs(args: Mapping[str, JsonValue]) -> bool:
    """Whether the model asked for no reference images at all (`source_image: "no_references"`)."""
    return args.get("source_image") == "no_references"


class _ToolFunction(TypedDict):
    name: str
    arguments: str


class _ToolCall(TypedDict):
    id: str
    type: str
    function: _ToolFunction


def _as_json(tool_calls: list[_ToolCall]) -> list[JsonValue]:
    """The tool calls as they go back to the model in the assistant message."""
    return [
        {
            "id": c["id"],
            "type": c["type"],
            "function": {"name": c["function"]["name"], "arguments": c["function"]["arguments"]},
        }
        for c in tool_calls
    ]


MEDIA_TOOLS = ("generate_image", "generate_video", "generate_audio")


class ToolsTurn(EditTurn):
    """The chat model's tool loop: streaming a round, running its generate_* and character / instruction calls."""

    def _chat(self, *, tools_enabled: bool) -> None:
        if not self.s.text_model:
            raise ModelNotSelectedError("text")
        model = self.s.text_model
        info = model_info("text", model)
        use_tools = tools_enabled and (info is None or info.get("supports_tools"))
        vision = info is None or "image" in (info.get("input_modalities") or [])
        messages = self._build_llm_messages(vision=vision, as_tool_calls=bool(use_tools and self._tools()))

        offer_tools = True
        for round_no in range(MAX_TOOL_ROUNDS):
            # Last round: withhold tools so the loop can't run forever. Rebuilt
            # each round: a character created mid-turn joins the name lists.
            tools = self._tools() if use_tools else []
            round_tools = (tools or None) if offer_tools and round_no < MAX_TOOL_ROUNDS - 1 else None
            text, tool_calls = self._stream_round(model, messages, round_tools)
            if self.cancel.is_set() or not tool_calls:
                return
            messages.append({"role": "assistant", "content": text or None, "tool_calls": _as_json(tool_calls)})
            results = self._run_tool_calls(tool_calls, messages)
            if results is None:
                return
            offer = self._offer_tools_next(offer_tools=offer_tools, text=text, tool_calls=tool_calls, results=results)
            if offer is None:
                return
            offer_tools = offer

    def _run_tool_calls(
        self, tool_calls: list[_ToolCall], messages: list[dict[str, JsonValue]]
    ) -> list[dict[str, JsonValue]] | None:
        """Run each tool call, adding its result to `messages`; None if the turn was cancelled."""
        results: list[dict[str, JsonValue]] = []
        for call in tool_calls:
            result = self._run_tool(call)
            results.append(result)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
            if self.cancel.is_set():
                return None
        return results

    @staticmethod
    def _offer_tools_next(
        *, offer_tools: bool, text: str, tool_calls: list[_ToolCall], results: list[dict[str, JsonValue]]
    ) -> bool | None:
        """Whether the next round still offers tools; None when the turn is over."""
        # A moderation block ends the turn: the user chooses Retry or
        # another model on the failed card (no automatic re-attempt)
        if any(r.get("moderated") for r in results):
            return None
        # Saving or changing a character or an instruction makes nothing to show — carry on
        made_media = any(c["function"]["name"] in MEDIA_TOOLS for c in tool_calls)
        if made_media and all(r.get("ok") for r in results):
            # The media was made. If the model also wrote its reply, the
            # reply is complete — asking it to continue just makes it
            # start over (duplicate story + duplicate image). If it called
            # the tool before writing anything, let it write, without tools.
            return None if text.strip() else False
        # (After a non-moderation failure the model keeps its tools and
        # can explain or try again.)
        return offer_tools

    def _tools(self) -> list[dict[str, JsonValue]]:
        names = list(dict.fromkeys(c.name for c in self.characters))  # a name shared by two is listed once
        tools: list[dict[str, JsonValue]] = []
        if self.s.image_model:
            tools += [with_character_arg(TOOLS_IMAGE, names), TOOLS_CREATE_CHARACTER]
        if self.characters:
            tools += [TOOLS_LIST_CHARACTERS, TOOLS_UPDATE_CHARACTER, TOOLS_DELETE_CHARACTER]
        if self.s.video_model:
            tools.append(with_character_arg(TOOLS_VIDEO, names))
        if self.s.audio_model:
            tools.append(TOOLS_AUDIO)
        # Needs no media model: applies to the chat model itself.
        tools += [TOOLS_CREATE_INSTRUCTION, TOOLS_LIST_INSTRUCTIONS, TOOLS_UPDATE_INSTRUCTION, TOOLS_DELETE_INSTRUCTION]
        return tools

    def _add_chunk_cost(self, chunk: ChatChunk) -> float:
        """Add the cost a chunk reports (providers send it with the usage); return what it added."""
        usage = chunk.get("usage")
        chunk_cost = usage.get("cost") if usage else None
        if isinstance(chunk_cost, int | float | str) and not isinstance(chunk_cost, bool):
            self.cost += float(chunk_cost)
            return float(chunk_cost)
        return 0.0

    @staticmethod
    def _merge_tool_call_deltas(calls: dict[int, _ToolCall], deltas: list[ToolCallDelta]) -> None:
        """Fold streamed tool-call fragments into the calls built so far (by slot index)."""
        for tc in deltas:
            slot = calls.setdefault(
                tc.get("index", 0),
                {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
            )
            call_id = tc.get("id")
            if isinstance(call_id, str):
                slot["id"] = call_id
            fn = tc.get("function") or {}
            fn_name, arguments = fn.get("name"), fn.get("arguments")
            slot["function"]["name"] += fn_name if isinstance(fn_name, str) else ""
            slot["function"]["arguments"] += arguments if isinstance(arguments, str) else ""

    def _stream_round(
        self, model: str, messages: list[dict[str, JsonValue]], tools: list[dict[str, JsonValue]] | None
    ) -> tuple[str, list[_ToolCall]]:
        """One chat completion, streamed to the UI."""
        text = ""
        calls: dict[int, _ToolCall] = {}
        finish = None
        if self.content and not self.content.endswith("\n\n"):
            self._append("\n\n")
        options = StreamOptions(
            tools, session_id=self.conv_id, max_seconds=CHAT_ROUND_SECONDS, should_stop=self.cancel.is_set
        )
        call = ChatCall(model)
        request_log.forget_last()
        try:
            for chunk in stream_chat(model, messages, options):
                if self.cancel.is_set():
                    break
                call.add(chunk, self._add_chunk_cost(chunk))
                for choice in chunk.get("choices") or []:
                    finish = choice.get("finish_reason") or finish
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        text += content
                        self._append(content)
                    self._merge_tool_call_deltas(calls, delta.get("tool_calls") or [])
        finally:  # a round that stops early still happened, and its provider may still have billed it
            call.tools = [c["function"]["name"] for c in calls.values() if c["function"]["name"]]
            call.exchange = request_log.take_last()
            self.calls.append(call.as_json())
        tool_calls = [c for _, c in sorted(calls.items()) if c["function"]["name"]]
        for i, c in enumerate(tool_calls):
            c["id"] = c["id"] or f"call_{i}"
        # Diagnostics: distinguishes "model never called the tool" from
        # "we failed to parse the call" when media goes missing
        log.info(
            "msg %s %s: finish=%s tools_offered=%s tool_calls=%s raw_call_slots=%d text_chars=%d",
            self.message_id,
            self.s.text_model,
            finish,
            bool(tools),
            [c["function"]["name"] for c in tool_calls],
            len(calls),
            len(text),
        )
        return text, tool_calls

    def _run_tool(self, call: _ToolCall) -> dict[str, JsonValue]:
        name = call["function"]["name"]
        args, error = self._parse_tool_arguments(call["function"]["arguments"])
        if args is None:
            return {"ok": False, "error": error or "Arguments were not valid JSON"}
        edited = self._run_edit_tool(name, args)
        if edited is not None:
            return edited
        if name not in MEDIA_TOOLS:
            return {"ok": False, "error": f"Unknown tool {name}"}
        # Models sometimes repeat a call word for word (twice in one response,
        # or again next round). Each would be billed, so a call identical to
        # one that already went through is answered without running it again.
        # A failed call isn't remembered, so the model can still retry it.
        fingerprint = f"{name}:{json.dumps(args, sort_keys=True)}"
        if fingerprint in self._calls_made:
            log.warning("msg %s: skipped a repeated %s call", self.message_id, name)
            return {"ok": True, "note": "Already made exactly this earlier in this reply — not made again."}
        result = self._audio_tool(args) if name == "generate_audio" else self._media_tool(name, args)
        if result.get("ok"):
            self._calls_made.add(fingerprint)
        return result

    def _media_tool(self, name: str, args: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return {"ok": False, "error": "prompt is required"}
        wants_latest = args.get("source_image") == "latest"
        source = self._latest_image() if wants_latest else None
        if wants_latest and not source:
            return {"ok": False, "error": "There is no earlier image in the conversation to use"}
        raw_names = args.get("characters")
        names = [name for name in raw_names if isinstance(name, str)] if isinstance(raw_names, list) else []
        chars = self._pick_characters(names, prompt)
        ignored = _no_refs(args) and not self._asked_no_refs()
        if ignored:  # a model's own whim isn't the user's say; dropped so history doesn't teach it either
            args = {k: v for k, v in args.items() if k != "source_image"}
        try:
            result = (
                self._image_tool(prompt, args, source, chars)
                if name == "generate_image"
                else self._video_tool(prompt, args, source, chars)
            )
        except openrouter.OpenRouterError as e:
            return {"ok": False, "error": str(e), "moderated": is_moderation_error(e)}
        if ignored and result.get("ok"):
            result.setdefault("note", _NO_REFS_IGNORED)
        return result

    def _asked_no_refs(self) -> bool:
        """Whether the user's latest message asks to send no reference images."""
        last = self._last_user()
        return bool(last and _ASKS_NO_REFS.search(last.content))

    @staticmethod
    def _parse_tool_arguments(arguments: str) -> tuple[Mapping[str, JsonValue] | None, str | None]:
        try:
            parsed = loads(arguments or "{}")
        except json.JSONDecodeError:
            return None, "Arguments were not valid JSON"
        if not isinstance(parsed, dict):
            return None, "Arguments must be a JSON object"
        return parsed, None

    def _audio_tool(self, args: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return {"ok": False, "error": "prompt is required"}
        try:
            self._generate_audio(prompt)
        except openrouter.OpenRouterError as e:
            return {"ok": False, "error": str(e), "moderated": is_moderation_error(e)}
        return {"ok": True, "result": AUDIO_TOOL_RESULT}

    def _image_tool(
        self, prompt: str, args: Mapping[str, JsonValue], source: str | None, chars: list[Character]
    ) -> dict[str, JsonValue]:
        # Aspect ratio is the composer's to set, not the chat model's. A ratio
        # picked there wins; left on "auto" it becomes the image model's own
        # "auto" value if it has one, else nothing — the model's natural shape.
        ratio = self.s.image_options.aspect_ratio or auto_ratio("image", self.s.image_model)
        refs, dropped = ([], []) if _no_refs(args) else self._image_refs(source, chars)
        ref_args = {k: args[k] for k in ("source_image", "characters") if k in args}
        self._generate_image(ImageSpec(prompt, ratio, refs, ref_args, chars, dropped))
        result: dict[str, JsonValue] = {"ok": True, "result": IMAGE_TOOL_RESULT}
        if chars:
            result["characters"] = [c.name for c in chars]
        chosen = self._chosen_images()
        if refs:
            result["reference_images"] = len(refs)
            if dropped:
                result["references_left_out"] = f"{len(dropped)} (the image model takes at most {len(refs)})"
            if set(refs) & set(chosen):
                result["chosen_by_user"] = len(set(refs) & set(chosen))
        elif (ref_args or chosen) and not self._accepts_refs():
            result["note"] = "The selected image model can't take reference images, so none were sent."
        return result

    def _frames(self, source: str | None) -> tuple[str | None, str | None]:
        """The first and last frame: first+last-frame models take the two most recent images, older one first."""
        if "last_frame" not in ((model_info("video", self.s.video_model) or {}).get("frame_images") or []):
            return source, None
        recent = self._latest_images(_FIRST_LAST_FRAMES)
        return (recent[1], recent[0]) if len(recent) == _FIRST_LAST_FRAMES else (source, None)

    def _video_tool(
        self, prompt: str, args: Mapping[str, JsonValue], source: str | None, chars: list[Character]
    ) -> dict[str, JsonValue]:
        # The composer's settings beat the model's guesses; an animated image's own shape does too
        opts = self.s.video_options
        ratio_arg = args.get("aspect_ratio")
        ratio = opts.aspect_ratio or (ratio_arg if isinstance(ratio_arg, str) and not source else None)
        duration_arg = args.get("duration")
        duration = opts.duration or (
            duration_arg if isinstance(duration_arg, int) and not isinstance(duration_arg, bool) else None
        )
        source, last = (source, None) if _no_refs(args) else self._frames(source)
        self._generate_video(VideoSpec(prompt, duration, ratio, source, chars, last_frame=last, no_refs=_no_refs(args)))
        return {"ok": True, "result": VIDEO_TOOL_RESULT}
