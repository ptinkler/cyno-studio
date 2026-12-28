"""The chat model's tool loop: streaming a round, running its generate_* / create_* calls."""

import json
import logging
from collections.abc import Mapping
from typing import Literal, TypedDict

from web.chat.calls import ChatCall
from web.chat.cast import adopt_grid, choose, grid_owners
from web.chat.catalogue import ModelInfo, auto_ratio, model_info
from web.chat.constants import (
    CHAT_ROUND_SECONDS,
    MAX_TOOL_ROUNDS,
)
from web.chat.errors import (
    ModelNotSelectedError,
)
from web.chat.generation import (
    is_moderation_error,
)
from web.chat.tools import (
    ASK_USER,
    AUDIO_TOOL_RESULT,
    IMAGE_MODEL_SEES,
    IMAGE_TOOL_RESULT,
    TOOLS_ASK,
    TOOLS_AUDIO,
    TOOLS_IMAGE,
    TOOLS_VIDEO,
    VIDEO_TOOL_RESULT,
    with_choices,
    with_references,
)
from web.chat.turn_ask import AskTurn
from web.chat.turn_generation import ImageSpec, VideoSpec
from web.core import request_log
from web.jsonutil import loads
from web.providers import StreamOptions, openrouter, stream_chat
from web.types import ChatChunk, JsonValue, ToolCallDelta

log = logging.getLogger(__name__)


class _ToolFunction(TypedDict):
    name: str
    arguments: str


class ToolCall(TypedDict):
    """One call the chat model made, put together from its streamed pieces."""

    id: str
    type: str
    function: _ToolFunction


def as_json(tool_calls: list[ToolCall]) -> list[JsonValue]:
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


class ToolsTurn(AskTurn):
    """The chat model's tool loop: streaming a round, running its generate_* and character / instruction calls."""

    def _chat(self, *, tools_enabled: bool) -> None:
        if not self.s.text_model:
            raise ModelNotSelectedError("text")
        model = self.s.text_model
        info = model_info("text", model)
        vision = info is None or "image" in (info.get("input_modalities") or [])
        # The tools go with every request the model can take them in. Where they may not be used (words only, the
        # last round) tool_choice is "none": providers then drop the tools from the prompt, so its cache misses.
        shown = (info is None or bool(info.get("supports_tools"))) and bool(self._tools())
        messages = self._build_llm_messages(vision=vision, as_tool_calls=shown)

        for round_no in range(MAX_TOOL_ROUNDS):
            # Rebuilt each round: a character created mid-turn brings the character tools
            tools = self._tools() if shown else None
            may_call = tools_enabled and round_no < MAX_TOOL_ROUNDS - 1  # the last round can't, so the loop ends
            text, tool_calls = self._stream_round(model, messages, tools, may_call=may_call)
            if self.cancel.is_set() or not may_call or not tool_calls:  # a call made when it may not isn't run
                return
            messages.append({"role": "assistant", "content": text or None, "tool_calls": as_json(tool_calls)})
            results = self._run_tool_calls(tool_calls, messages)
            if results is None:
                return
            after = self._after_tools(text, tool_calls, results)
            if after != "again":
                self._finish_media(model, messages, tools, after)
                return

    def _finish_media(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        after: Literal["done", "write"],
    ) -> None:
        """End the reply once its media is made: with its words, if it has none yet."""
        if after == "write":
            self._write_after_media(model, messages, tools)

    def _write_after_media(
        self, model: str, messages: list[dict[str, JsonValue]], tools: list[dict[str, JsonValue]] | None
    ) -> None:
        """The reply's words, once its media is made. A call made here isn't run.

        Asked with the tools still allowed, so the request reads the cache the one before it wrote. Only a model
        that calls a tool instead of writing is asked again with them off, at full price.
        """
        text, calls = self._stream_round(model, messages, tools, may_call=True)
        if calls and not text.strip() and not self.cancel.is_set():
            self._stream_round(model, messages, tools, may_call=False)

    def _run_tool_calls(
        self, tool_calls: list[ToolCall], messages: list[dict[str, JsonValue]]
    ) -> list[dict[str, JsonValue]] | None:
        """Run each tool call, adding its result to `messages`; None if the turn ends here (cancelled, or a question).

        A question goes first: what was called beside it waits for the answer.
        """
        results: list[dict[str, JsonValue]] = []
        for call in sorted(tool_calls, key=lambda c: c["function"]["name"] != ASK_USER):
            result = self._run_tool(call)
            results.append(result)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
            if self.cancel.is_set() or self.asked:
                return None
        return results

    @staticmethod
    def _after_tools(
        text: str, tool_calls: list[ToolCall], results: list[dict[str, JsonValue]]
    ) -> Literal["done", "write", "again"]:
        """What follows a round's calls: nothing, the reply's words, or another round with tools."""
        # A moderation block ends the turn: the user chooses Retry or
        # another model on the failed card (no automatic re-attempt)
        if any(r.get("moderated") for r in results):
            return "done"
        # Saving or changing a character or an instruction makes nothing to show — carry on
        made_media = any(c["function"]["name"] in MEDIA_TOOLS for c in tool_calls)
        if made_media and all(r.get("ok") for r in results):
            # The media was made. If the model also wrote its reply, the
            # reply is complete — asking it to continue just makes it
            # start over (duplicate story + duplicate image). If it called
            # the tool before writing anything, let it write.
            return "done" if text.strip() else "write"
        # (After a non-moderation failure the model keeps its tools and
        # can explain or try again.)
        return "again"

    def _tools(self) -> list[dict[str, JsonValue]]:
        tools: list[dict[str, JsonValue]] = []
        if self.s.image_model:
            image = model_info("image", self.s.image_model) or {}
            tool = with_choices(TOOLS_IMAGE, image.get("aspect_ratios") or [])
            if self._accepts_refs():
                what = _at_most("Pictures to give the image model, in order.", self._max_refs())
                tool = with_references(tool, what, "" if image.get("conversational") else IMAGE_MODEL_SEES)
            tools.append(tool)
        if self.s.video_model:
            video = model_info("video", self.s.video_model)
            tool = with_choices(
                TOOLS_VIDEO, (video or {}).get("aspect_ratios") or [], (video or {}).get("durations") or []
            )
            what = _video_pictures(video)
            tools.append(with_references(tool, what) if what else tool)
        if self.s.audio_model:
            tools.append(TOOLS_AUDIO)
        tools.append(TOOLS_ASK)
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
    def _merge_tool_call_deltas(calls: dict[int, ToolCall], deltas: list[ToolCallDelta]) -> None:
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

    def _take_words(self, content: object, *, quiet: bool) -> str:
        """The words in a streamed piece, sent on to the UI unless `quiet`."""
        words = content if isinstance(content, str) else ""
        if words and not quiet:
            self._append(words)
        return words

    def _stream_round(
        self,
        model: str,
        messages: list[dict[str, JsonValue]],
        tools: list[dict[str, JsonValue]] | None,
        *,
        may_call: bool,
        quiet: bool = False,
    ) -> tuple[str, list[ToolCall]]:
        """One chat completion, streamed to the UI (`quiet`: only returned)."""
        text = ""
        calls: dict[int, ToolCall] = {}
        finish = None
        if not quiet:
            self._new_paragraph()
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
                    text += self._take_words(delta.get("content"), quiet=quiet)
                    self._merge_tool_call_deltas(calls, delta.get("tool_calls") or [])
        finally:  # a round that stops early still happened, and its provider may still have billed it
            call.tools = [c["function"]["name"] for c in calls.values() if c["function"]["name"]]
            call.exchange = request_log.take_last()
            self.calls.append(call.as_json())
            self._save_spend()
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

    def _run_tool(self, call: ToolCall) -> dict[str, JsonValue]:
        name = call["function"]["name"]
        args, error = self._parse_tool_arguments(call["function"]["arguments"])
        if args is None:
            return {"ok": False, "error": error or "Arguments were not valid JSON"}
        if name == ASK_USER:
            return self._ask(args)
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
        first = len(self.made)
        result = self._audio_tool(args) if name == "generate_audio" else self._media_tool(name, args)
        if result.get("ok"):
            self._calls_made.add(fingerprint)
        # Each version keeps the call that asked for it and what that call got back, so later turns replay them
        asked: dict[str, JsonValue] = {"name": name, "arguments": call["function"]["arguments"]}
        for item in self.made[first:]:
            self._update_media(item, call=asked, call_result=json.dumps(result))
        return result

    def _media_tool(self, name: str, args: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return {"ok": False, "error": "prompt is required"}
        refs, error = self._named_pictures(args, name)
        if error:
            return {"ok": False, "error": error}
        try:
            result = (
                self._image_tool(prompt, args, refs)
                if name == "generate_image"
                else self._video_tool(prompt, args, refs)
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

    def _named_pictures(self, args: Mapping[str, JsonValue], name: str) -> tuple[list[str], str | None]:
        """The pictures a call names in `references`, or why they can't be used (said to the model as it is)."""
        raw = args.get("references")
        if raw is None:
            return [], None
        if not isinstance(raw, list) or not all(isinstance(r, str) for r in raw):
            return [], "references must be a list of picture ids"
        image = name == "generate_image"
        grids = image or _takes_grids(model_info("video", self.s.video_model))
        ids = choose([r for r in raw if isinstance(r, str)], self.characters, grids=grids)
        known, owners = self.pictures(), grid_owners(self.characters)
        if missing := [i for i in ids if i not in known and i not in owners]:
            return [], f"No picture with id {', '.join(missing)} in this chat"
        most = self._image_max_refs() if image else self._video_max_refs()
        if most == 0 and ids:
            return [], "The selected model takes no pictures"
        if most is not None and len(ids) > most:
            return [], f"The selected model takes at most {most} pictures; {len(ids)} were named"
        return [adopt_grid(self.conv_id, owners[i]) if i in owners else known[i] for i in ids], None

    def _image_max_refs(self) -> int | None:
        return self._max_refs() if self._accepts_refs() else 0

    def _video_max_refs(self) -> int | None:
        info = model_info("video", self.s.video_model)
        if info is None:
            return None  # not in the model list (yet): the provider says if it can't
        if info.get("reference_images") or info.get("family") == "motion":
            return info.get("max_refs")
        frames = info.get("frame_images") or []
        return 2 if "last_frame" in frames else 1 if "first_frame" in frames else 0

    def _image_tool(self, prompt: str, args: Mapping[str, JsonValue], refs: list[str]) -> dict[str, JsonValue]:
        # The chat model picks the shape (from the ratios the image model takes); left out, it's the image
        # model's own "auto" value if it has one, else nothing: the model's natural shape. The composer's
        # ratio is for Image mode only.
        ratios = (model_info("image", self.s.image_model) or {}).get("aspect_ratios") or []
        ratio_arg = args.get("aspect_ratio")
        picked = ratio_arg if isinstance(ratio_arg, str) and (not ratios or ratio_arg in ratios) else None
        ratio = picked or auto_ratio("image", self.s.image_model)
        self._generate_image(ImageSpec(prompt, ratio, refs))
        return {"ok": True, "result": IMAGE_TOOL_RESULT, "picture_id": str(self.made[-1].get("id"))}

    def _video_tool(self, prompt: str, args: Mapping[str, JsonValue], refs: list[str]) -> dict[str, JsonValue]:
        # The chat model picks the shape and length (from what the video model takes; fit_video_params snaps
        # anything else); an animated picture's own shape beats its ratio. The composer's are for Video mode.
        takes_last = "last_frame" in ((model_info("video", self.s.video_model) or {}).get("frame_images") or [])
        source = refs[0] if refs else None
        last = refs[1] if takes_last and len(refs) > 1 else None
        ratio_arg = args.get("aspect_ratio")
        ratio = ratio_arg if isinstance(ratio_arg, str) and not source else None
        duration_arg = args.get("duration")
        duration = duration_arg if isinstance(duration_arg, int) and not isinstance(duration_arg, bool) else None
        self._generate_video(VideoSpec(prompt, duration, ratio, source, last_frame=last, attached=refs))
        return {"ok": True, "result": VIDEO_TOOL_RESULT}


def _at_most(what: str, most: int | None) -> str:
    return f"{what} At most {most}." if most else what


def _takes_grids(info: ModelInfo | None) -> bool:
    """Whether the video model only looks at its pictures: one that opens on or animates a picture can't take a grid."""
    return info is not None and bool(info.get("reference_images")) and not info.get("frame_images")


def _video_pictures(info: ModelInfo | None) -> str:
    """What the video model does with pictures ('' when it takes none)."""
    if info is None:
        return "The first picture is the video's opening frame."
    if info.get("reference_images") or info.get("family") == "motion":
        return _at_most("Pictures the video model uses as references, in order.", info.get("max_refs"))
    frames = info.get("frame_images") or []
    if "last_frame" in frames:
        return "The first picture is the video's opening frame, a second its closing frame."
    if "first_frame" in frames:
        return "The picture the video opens on (one)."
    return ""
