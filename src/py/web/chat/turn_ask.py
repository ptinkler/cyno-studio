"""The chat model's question to the user: the reply stops at it, and carries on once it is answered."""

from collections.abc import Mapping

from web.chat import wordings
from web.chat.turn_generation import GenerationTurn
from web.jsonutil import as_list, as_object, as_str
from web.types import JsonValue


class AskTurn(GenerationTurn):
    """A turn whose chat model may ask the user something before it goes on."""

    asked: bool = False  # the reply stops at a question until it is answered

    def _ask(self, args: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        question = (as_str(args.get("question")) or "").strip()
        if not question:
            return {"ok": False, "error": "question is required"}
        if not self.content[len(self.kept) :].rstrip().endswith(question):  # some models write it out as well
            self._say(question)
        options = [o for raw in as_list(args.get("options")) if (o := self._option(raw))]
        asked: dict[str, JsonValue] = {"question": question, "options": options, "answer": None}
        called = [m for m in self.made if m.get("call")]
        if called:
            asked["made"] = [{"call": as_object(m.get("call")), "result": m.get("call_result")} for m in called]
        self.questions.append(asked)
        self.db.update_chat_message(self.message_id, questions_json=wordings.questions_json(self.questions))
        self.asked = True
        return {"ok": True}

    def _option(self, raw: JsonValue) -> dict[str, JsonValue] | None:
        """An option as it is stored (None: it has no words). One that is only a string is its label."""
        option = as_object(raw)
        label = (as_str(raw) or as_str(option.get("label")) or "").strip()
        if not label:
            return None
        picture = as_str(option.get("picture"))
        return {"label": label, "picture": picture, "file": self._chat_pictures().get(picture) if picture else None}
