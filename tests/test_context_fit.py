"""How much of a chat fits a model's window: the newest messages, the oldest dropped in whole steps."""

from web.chat import context_fit
from web.core.metadata.models import ChatMessage


def _chat(pairs: int, chars: int = 400) -> list[ChatMessage]:
    out: list[ChatMessage] = []
    for i in range(pairs):
        out.append(ChatMessage(id=2 * i, role="user", content=f"q{i} " + "x" * chars, media_json="[]"))
        out.append(ChatMessage(id=2 * i + 1, role="assistant", content=f"a{i}", media_json="[]"))
    return out


class TestFit:
    """Tests for context_fit.fit."""

    def test_an_unknown_window_keeps_everything(self) -> None:
        """Test that a model whose window isn't listed gets the whole chat."""
        chat = _chat(50)
        assert context_fit.fit(chat, None, vision=True) == chat

    def test_a_chat_that_fits_is_kept_whole(self) -> None:
        """Test that nothing is dropped while the chat fits."""
        chat = _chat(5)
        assert context_fit.fit(chat, 100_000, vision=True) == chat

    def test_the_cut_stays_put_while_the_chat_grows(self) -> None:
        """Test that adding messages leaves the start unchanged until a whole step is used up (so it stays cached)."""
        starts = {context_fit.fit(_chat(n), 3000, vision=True)[0].id for n in range(30, 34)}
        assert starts == {20}
        assert context_fit.fit(_chat(34), 3000, vision=True)[0].id == 40  # the next step

    def test_the_window_starts_on_a_user_message(self) -> None:
        """Test that a cut landing on a reply moves on to the next prompt."""
        chat = _chat(30)
        chat.insert(20, ChatMessage(id=999, role="assistant", content="extra", media_json="[]"))
        assert context_fit.fit(chat, 3000, vision=True)[0].role == "user"

    def test_pictures_count_only_for_vision_models(self) -> None:
        """Test that a message's images add to its size only when they are sent as pictures."""
        msg = ChatMessage(id=1, role="assistant", content="", media_json='[{"kind": "image", "file": "a.png"}]')
        assert context_fit.message_tokens(msg, vision=True) == context_fit.IMAGE_TOKENS
        assert context_fit.message_tokens(msg, vision=False) == 0
