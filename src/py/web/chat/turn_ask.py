"""The chat model's question to the user: put in the reply's words, its options kept beside them as buttons."""

import json
from collections.abc import Mapping

from web.chat.turn_generation import GenerationTurn
from web.jsonutil import as_list, as_object, as_str
from web.types import JsonValue


class AskTurn(GenerationTurn):
    """A turn whose chat model may ask instead of making something; the user's next message is the answer."""

    asked: bool = False  # the reply ends with a question: nothing more runs in it

    def _ask(self, args: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        question = (as_str(args.get("question")) or "").strip()
        if not question:
            return {"ok": False, "error": "question is required"}
        if not self.content.rstrip().endswith(question):  # some models write it out as well
            self._say(question)
        options = [o for raw in as_list(args.get("options")) if (o := self._option(raw))]
        msg = self.db.get_chat_message(self.message_id)
        earlier = msg.questions if msg else []  # a redone reply keeps those its other wordings ask
        asked: dict[str, JsonValue] = {"question": question, "options": options}
        self.db.update_chat_message(self.message_id, questions_json=json.dumps([*earlier, asked]))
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
