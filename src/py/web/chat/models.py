"""Pydantic request bodies for the chat API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from web.types import JsonValue


class ConversationCreate(BaseModel):
    """Fields for creating a chat and its attached settings."""

    title: str | None = None
    kind: str | None = None  # "chat" (default) or "gallery" — the thread's landing view
    text_model: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    space_id: int | None = None  # the chat's space (null = unfiled)
    # Attached to this chat
    instruction_ids: list[int] = []
    instruction_group_ids: list[int] = []
    character_ids: list[int] = []
    paused_instructions: dict[str, list[int]] = {}  # snippets/groups paused in this chat


class ConversationUpdate(BaseModel):
    """Fields that can be changed on an existing chat."""

    title: str | None = None
    text_model: str | None = None
    image_model: str | None = None
    video_model: str | None = None
    space_id: int | None = None  # explicit null moves the chat to Unfiled
    instruction_ids: list[int] | None = None  # explicit [] detaches all snippets
    instruction_group_ids: list[int] | None = None  # explicit [] detaches all groups
    character_ids: list[int] | None = None
    # Instruction snippets/groups paused in this chat: {"instruction" |
    # "instruction_group": [ids]} — attached but not sent until resumed
    paused_instructions: dict[str, list[int]] | None = None
    pinned: bool | None = None
    kind: str | None = None  # "chat" or "gallery"


class InstructionIn(BaseModel):
    """Name and text for an instruction snippet."""

    name: str = Field(min_length=1, max_length=255)
    content: str = Field(default="", max_length=20000)


class InstructionGroupIn(BaseModel):
    """Name and ordered instruction snippets for a group."""

    name: str = Field(min_length=1, max_length=255)
    snippet_ids: list[int] = []


# Global defaults and a space's defaults share this shape (three id-lists)
class ModelFavouritesIn(BaseModel):
    """Starred model ids per picker kind."""

    model_favourites: dict[Literal["text", "image", "video", "audio"], list[str]]


MAX_PRESETS = 200


class PresetsIn(BaseModel):
    """The composer's presets, replaced as a whole."""

    presets: list[dict[str, JsonValue]] = Field(max_length=MAX_PRESETS)


class TitleModelIn(BaseModel):
    """Optional model used to generate new chat titles."""

    title_model: str | None = None  # None / empty = use the chat's own model


class CheckPicturesIn(BaseModel):
    """Whether the chat model looks at a picture it made and asks what to do if something is off."""

    check_pictures: bool


class SpaceIn(BaseModel):
    """A chat space's name."""

    name: str = Field(min_length=1, max_length=255)


class TurnOptions(BaseModel):
    """Optional generation settings shared by image and video modes."""

    aspect_ratio: str | None = None
    resolution: str | None = None
    duration: int | None = None
    generate_audio: bool | None = None
    seed: int | None = Field(default=None, ge=0)  # unset: random


class ImageTurnOptions(TurnOptions):
    """Image options carry a quality and mode, and the camera move for Pollo's Camera Angle tool (unset: defaults)."""

    quality: str | None = None
    mode: str | None = None  # GPT Image's flare / sunburst, an upscaler's kind

    azimuth: int | None = None  # around the subject, in degrees (0, 30 … 330)
    elevation: int | None = None  # camera height, -30 … 30
    zoom: int | None = None  # 0 … 10


class VideoTurnOptions(TurnOptions):
    """Video options carry one extra: whether the length was left on Auto.

    The
    duration still arrives resolved (the source clip's length, or the model's
    default), so without this flag "reuse these settings" couldn't tell a
    hand-picked 30s from an auto 30s.
    """

    duration_auto: bool = False
    mode: str | None = None  # the model's mode (Pollo: an upscale kind, Aleph fast/pro, a video-to-video style)


class AudioOptions(BaseModel):
    """Speech / music settings; each applies only to models that take it."""

    voice: str | None = None  # a Pollo voice id (speech)
    speed: float | None = None
    volume: float | None = None
    pitch: int | None = None
    instrumental: bool | None = None  # music
    vocal_gender: str | None = None  # "m" | "f"
    style: str | None = None  # style + title together = lyrics mode
    title: str | None = None
    negative_prompt: str | None = None
    duration: int | None = None


class ComposerSettings(BaseModel):
    """What the composer remembers per chat, so reopening the chat restores it.

    These are the turn settings that are not a conversation column of their own: it is the part of
    `TurnSettings` saved on the conversation (see `remember_settings`), and what the API returns as
    `Conversation.settings`.
    """

    # Every field has a default, and is always present in what the API serves
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    mode: Literal["auto", "text", "image", "video", "audio"] = "auto"
    audio_model: str | None = None  # remembered here, not a conversation column
    # The composer's picks, applied in every mode (Auto included). Unset =
    # the chat model's choice (Auto), else the media model's default.
    image_options: ImageTurnOptions = ImageTurnOptions()
    video_options: VideoTurnOptions = VideoTurnOptions()
    audio_options: AudioOptions = AudioOptions()


class TurnSettings(ComposerSettings):
    """Model, history, and media-generation settings for a chat turn."""

    text_model: str | None = None
    image_model: str | None = None
    video_model: str | None = None


class EstimateRequest(BaseModel):
    """Inputs used to estimate the cost of a media generation."""

    model: str
    kind: str  # image | video | audio
    duration: int | None = None
    aspect_ratio: str | None = None
    resolution: str | None = None
    generate_audio: bool | None = None
    quality: str | None = None  # image quality and mode change Pollo's price
    mode: str | None = None
    n_images: int = 0
    prompt: str = ""  # audio prices by the text
    audio_options: AudioOptions = AudioOptions()


class SendMessage(TurnSettings):
    """Turn settings and content for a new user message."""

    content: str = ""
    attachments: list[str] = []  # filenames returned by the attachments endpoint
    lane: str | None = None  # 'gallery' = a standalone exchange beside the chat


class RetryMessage(TurnSettings):
    """Turn settings and assistant message ID to retry."""

    message_id: int  # the assistant message to regenerate


class AnswerQuestion(TurnSettings):
    """Turn settings and the answer to the question a reply stopped at."""

    message_id: int  # the assistant message that asks
    answer: str = Field(min_length=1)


class EditMessage(TurnSettings):
    """Turn settings and replacement content for a user message."""

    message_id: int  # the user message to rewrite and resend
    content: str


class SwitchBranch(BaseModel):
    """Message whose newest descendant should become the shown branch."""

    message_id: int  # show the branch this message is on (its newest version)


class ForkConversation(BaseModel):
    """Message at which to create a branched conversation."""

    message_id: int  # a prompt (the new chat ends with it and its reply) or a reply


class DescribeCharacter(BaseModel):
    """What the Describe button sends: the model that writes it, the name, whose story, and the pictures."""

    model: str  # the chat model that writes it
    name: str = Field(default="", max_length=100)
    conversation_id: str | None = None  # the chat whose story it draws on
    # The character's pictures as data URLs, shrunk in the browser (a new character's aren't saved yet)
    pictures: list[str] = Field(default_factory=list, max_length=6)


class EnhancePrompt(BaseModel):
    """Prompt, model, and media kind for prompt enhancement."""

    prompt: str = Field(min_length=1, max_length=8000)
    model: str  # the chat model that rewrites it
    kind: str = "image"  # "image" or "video"
