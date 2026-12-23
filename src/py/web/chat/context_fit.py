"""How much of a chat fits a model's context window.

The newest messages go. When the chat outgrows the window, the oldest are dropped in whole steps, so the start of
the request stays the same from one reply to the next and the provider can serve it from its prompt cache.
"""

from web.core.metadata.models import ChatMessage

CHARS_PER_TOKEN = 4
IMAGE_TOKENS = 1200  # one CHAT_PREVIEW_SIZE picture, roughly, on any provider
FILL = 0.8  # of the window; the rest is room for the reply and for the estimate being off
DROP_STEP = 20  # messages dropped at a time


def message_tokens(msg: ChatMessage, *, vision: bool) -> int:
    """A rough count of what a message costs in the request: its words, its media's prompts and its pictures."""
    chars = len(msg.content or "")
    images = 0
    for item in msg.shown_media:
        prompt = item.get("prompt")
        chars += len(prompt) if isinstance(prompt, str) else 0
        images += item.get("kind") == "image"
    return chars // CHARS_PER_TOKEN + (images * IMAGE_TOKENS if vision else 0)


def fit(history: list[ChatMessage], context_length: int | None, *, vision: bool) -> list[ChatMessage]:
    """The newest messages that fit `context_length` (unknown: all of them), starting on a user message.

    The number dropped is rounded up to a whole DROP_STEP, so the cut only moves when a step is used up.
    """
    if not context_length:
        return history
    sizes = [message_tokens(m, vision=vision) for m in history]
    over = sum(sizes) - context_length * FILL
    dropped = 0
    while over > 0 and dropped < len(history):
        over -= sizes[dropped]
        dropped += 1
    if not dropped:
        return history
    cut = min(len(history) - 1, -(-dropped // DROP_STEP) * DROP_STEP)
    window = history[cut:]
    while window and window[0].role != "user":  # never a reply without the prompt that caused it
        window = window[1:]
    return window or history[-1:]
