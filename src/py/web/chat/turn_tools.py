"""The chat model's tool loop: streaming a round, running its generate_* / create_* calls."""

import json
import logging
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
    with_choices,
)
from web.chat.turn_edit_tools import EditTurn
from web.chat.turn_generation import ImageSpec, VideoSpec
from web.core import request_log
from web.core.metadata.models import Character
from web.jsonutil import loads
from web.providers import StreamOptions, openrouter, stream_chat
from web.types import ChatChunk, JsonValue, ToolCallDelta

log = logging.getLogger(__name__)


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
        vision = info is None or "image" in (info.get("input_modalities") or [])
        # The tools go with every request the model can take them in, Chat mode included, so the request starts
        # the same whichever mode it's in (and stays cached). Where they may not be used (Chat mode, the last
        # round) they are sent with tool_choice "none".
        shown = (info is None or bool(info.get("supports_tools"))) and bool(self._tools())
        messages = self._build_llm_messages(vision=vision, as_tool_calls=shown)

        offer_tools = tools_enabled
        for round_no in range(MAX_TOOL_ROUNDS):
            # Rebuilt each round: a character created mid-turn brings the character tools
            tools = self._tools() if shown else None
            may_call = offer_tools and round_no < MAX_TOOL_ROUNDS - 1  # the last round can't, so the loop ends
            text, tool_calls = self._stream_round(model, messages, tools, may_call=may_call)
            if not may_call:
                tool_calls = []  # a model that calls one anyway isn't obeyed
            if self.cancel.is_set() or not tool_calls:
                return
            messages.append({"role": "assistant", "content": text or None, "tool_calls": _as_json(tool_calls)})
            results = self._run_tool_calls(tool_calls, messages)
            if results is None:
                return
            # Kept as sent, so later turns replay what really happened (a cancelled round is left out whole)
            self.transcript.append({"tool_calls": _as_json(tool_calls), "results": [json.dumps(r) for r in results]})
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
        tools: list[dict[str, JsonValue]] = []
        if self.s.image_model:
            image = model_info("image", self.s.image_model) or {}
            tools += [with_choices(TOOLS_IMAGE, image.get("aspect_ratios") or []), TOOLS_CREATE_CHARACTER]
        if self.characters:
            tools += [TOOLS_LIST_CHARACTERS, TOOLS_UPDATE_CHARACTER, TOOLS_DELETE_CHARACTER]
        if self.s.video_model:
            video = model_info("video", self.s.video_model) or {}
            tools.append(with_choices(TOOLS_VIDEO, video.get("aspect_ratios") or [], video.get("durations") or []))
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
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        *,
        may_call: bool,
    ) -> tuple[str, list[_ToolCall]]:
        """One chat completion, streamed to the UI."""
        text = ""
        calls: dict[int, _ToolCall] = {}
        finish = None
        if self.content and not self.content.endswith("\n\n"):
            self._append("\n\n")
        options = StreamOptions(
            tools,
            tool_choice=None if may_call or not tools else "none",
            session_id=self.conv_id,
            max_seconds=CHAT_ROUND_SECONDS,
            should_stop=self.cancel.is_set,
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
        chars = self.cast
        try:
            result = (
                self._image_tool(prompt, args, chars)
                if name == "generate_image"
                else self._video_tool(prompt, args, chars)
            )
        except openrouter.OpenRouterError as e:
            return {"ok": False, "error": str(e), "moderated": is_moderation_error(e)}
        return result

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

    def _image_tool(self, prompt: str, args: Mapping[str, JsonValue], chars: list[Character]) -> dict[str, JsonValue]:
        # The chat model picks the shape (from the ratios the image model takes); left out, it's the image
        # model's own "auto" value if it has one, else nothing: the model's natural shape. The composer's
        # ratio is for Image mode only.
        ratios = (model_info("image", self.s.image_model) or {}).get("aspect_ratios") or []
        ratio_arg = args.get("aspect_ratio")
        picked = ratio_arg if isinstance(ratio_arg, str) and (not ratios or ratio_arg in ratios) else None
        ratio = picked or auto_ratio("image", self.s.image_model)
        refs, dropped = self._image_refs(chars)
        self._generate_image(ImageSpec(prompt, ratio, refs, chars, dropped))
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
        elif chosen and not self._accepts_refs():
            result["note"] = "The selected image model can't take reference images, so none were sent."
        return result

    def _frames(self) -> tuple[str | None, str | None]:
        """The first and last frame: the images the user switched on, in that order (none: from words alone).

        The second is the last frame only for a model that takes one.
        """
        chosen = self._chosen_images()
        takes_last = "last_frame" in ((model_info("video", self.s.video_model) or {}).get("frame_images") or [])
        first = chosen[0] if chosen else None
        last = chosen[1] if takes_last and len(chosen) > 1 else None
        return first, last

    def _video_tool(self, prompt: str, args: Mapping[str, JsonValue], chars: list[Character]) -> dict[str, JsonValue]:
        # The chat model picks the shape and length (from what the video model takes; fit_video_params snaps
        # anything else); an animated picture's own shape beats its ratio. The composer's are for Video mode.
        source, last = self._frames()
        ratio_arg = args.get("aspect_ratio")
        ratio = ratio_arg if isinstance(ratio_arg, str) and not source else None
        duration_arg = args.get("duration")
        duration = duration_arg if isinstance(duration_arg, int) and not isinstance(duration_arg, bool) else None
        self._generate_video(VideoSpec(prompt, duration, ratio, source, chars, last_frame=last))
        return {"ok": True, "result": VIDEO_TOOL_RESULT}
