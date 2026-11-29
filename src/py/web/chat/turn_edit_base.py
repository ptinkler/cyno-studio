"""What the character and instruction tools share: results, asking the user, and attaching to the chat."""

from collections.abc import Mapping
from typing import Literal

from web.chat import approvals
from web.chat.constants import APPROVAL_SECONDS
from web.chat.helpers import inherited_ids
from web.chat.schemas import ApprovalEvent
from web.chat.turn_generation import GenerationTurn
from web.types import JsonValue

Result = dict[str, JsonValue]


def fail(error: str) -> Result:
    """A tool result that says it didn't work, and why."""
    return {"ok": False, "error": error}


def text_arg(args: Mapping[str, JsonValue], key: str, limit: int) -> str:
    """A string argument, trimmed and cut to `limit` ('' when absent)."""
    value = args.get(key)
    return value.strip()[:limit] if isinstance(value, str) else ""


def wants_library(args: Mapping[str, JsonValue]) -> bool:
    """Whether the model asked to change the saved original rather than this chat's copy."""
    return args.get("scope") == "library"


def preview(value: str, limit: int = 300) -> str:
    """The start of a long text, for showing the user what a change says."""
    return value if len(value) <= limit else value[:limit].rstrip() + "…"


class EditBase(GenerationTurn):
    """Asking the user to approve a change, and moving characters and instructions on and off the chat."""

    def _approved(
        self, *, action: Literal["update", "delete"], kind: Literal["character", "instruction"], name: str, summary: str
    ) -> bool:
        """Ask the user to approve a change to a saved item; waits for the answer (a silence is a no)."""

        def announce(approval_id: str, status: approvals.Status) -> None:
            self.emit(
                ApprovalEvent(
                    type="approval", id=approval_id, status=status, action=action, kind=kind, name=name, summary=summary
                )
            )

        return approvals.ask(self.conv_id, self.cancel, announce, APPROVAL_SECONDS)

    @staticmethod
    def _declined() -> Result:
        return fail("The user declined, or didn't answer in time. Nothing was changed.")

    def _swap_attached(self, kind: str, *, add: int | None = None, remove: int | None = None) -> bool:
        """Attach `add` to the chat and take `remove` off it (a default it inherits is hidden instead).

        False, changing nothing, when `remove` is neither the chat's own nor a default (it comes from a group).
        """
        conv = self.db.get_conversation(self.conv_id)
        if conv is None:
            return False
        own = list(conv.character_ids if kind == "character" else conv.instruction_ids)
        hidden = conv.hidden_defaults
        if remove is not None:
            from_defaults = remove in inherited_ids(conv)[kind]
            if remove not in own and not from_defaults:
                return False
            own = [i for i in own if i != remove]
            if from_defaults:
                hidden = {**hidden, kind: [*hidden.get(kind, []), remove]}
        if add is not None:
            own.append(add)
        field = "character_ids" if kind == "character" else "instruction_ids"
        self.db.update_conversation(self.conv_id, hidden_defaults=hidden, **{field: own})
        return True
