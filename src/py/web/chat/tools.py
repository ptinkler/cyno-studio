"""The system and title prompts and the tool schemas the chat model is given.

The tools are generate_*; the helpers add the choices and the `references` argument the selected models take.
"""

from collections.abc import Mapping

from web.jsonutil import as_object
from web.types import JsonValue

TITLE_PROMPT = """Write a short title, 2 to 6 words, for a chat that starts with the message below. \
Reply with the title alone: no quotes, no "Title:", no full stop.

Message:
{prompt}"""

SYSTEM_PROMPT = """You are an assistant in a chat app. You have generate_image, generate_video and \
generate_audio tools, which create media with the models the user has selected; the result is shown \
to the user in the chat.

Bracketed notes in the conversation history record media made other than by your tool calls.

Today's date is {today}."""

IMAGE_TOOL_RESULT = "Image generated; it is shown to the user."
VIDEO_TOOL_RESULT = "Video job started; it is shown to the user once rendering finishes."
AUDIO_TOOL_RESULT = "Audio job started; it is shown to the user once it is ready."

TOOLS_IMAGE: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": "generate_image",
        "description": ("Generate an image from a text prompt."),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Detailed description of the image to create."},
            },
            "required": ["prompt"],
        },
    },
}

TOOLS_AUDIO: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": "generate_audio",
        "description": (
            "Generate audio with the user's selected audio model: speech (the exact text to be spoken) or a "
            "song / music track (a description of it, or its lyrics). Voice and other settings are the "
            "user's to choose. Runs in the background."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The text to speak, or the music description / lyrics."},
            },
            "required": ["prompt"],
        },
    },
}

TOOLS_VIDEO: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": "generate_video",
        "description": ("Generate a short video from a text prompt. Runs in the background for a few minutes."),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Detailed description of the scene, action and camera motion.",
                },
                "duration": {"type": "integer", "description": "Length in seconds. Leave out for the model's default."},
            },
            "required": ["prompt"],
        },
    },
}


def with_choices(
    tool: Mapping[str, JsonValue], ratios: list[str], durations: list[int] | None = None
) -> dict[str, JsonValue]:
    """A generate_* tool offering only the aspect ratios (and video lengths) the selected model takes."""
    fn = as_object(tool["function"])
    params = as_object(fn["parameters"])
    properties = dict(as_object(params["properties"]))
    if ratios:
        properties["aspect_ratio"] = {
            "type": "string",
            "enum": list[JsonValue](ratios),
            "description": "Shape of the result. Leave out for the model's default.",
        }
    if durations:
        properties["duration"] = {
            "type": "integer",
            "enum": list[JsonValue](durations),
            "description": "Length in seconds. Leave out for the model's default.",
        }
    return {**tool, "function": {**fn, "parameters": {**params, "properties": properties}}}


EDITING_HOW = (
    "To change a picture, put it first. Say in the prompt what each picture is for and what to take from it "
    '("image 1 is the scene, image 2 is the character"), and describe the whole finished picture, '
    "including what stays the same."
)

REFERENCES_HOW = (
    'Ids of pictures from this chat or its characters, from their "[picture id: …]" tags, e.g. ["a3f9c2e1", "c12"]. '
    "Leave out to send none."
)


def with_references(tool: Mapping[str, JsonValue], what: str) -> dict[str, JsonValue]:
    """A generate_* tool that takes pictures by id: `what` says what the model does with them."""
    fn = as_object(tool["function"])
    params = as_object(fn["parameters"])
    properties = {
        **as_object(params["properties"]),
        "references": {"type": "array", "items": {"type": "string"}, "description": f"{what} {REFERENCES_HOW}"},
    }
    return {**tool, "function": {**fn, "parameters": {**params, "properties": properties}}}
