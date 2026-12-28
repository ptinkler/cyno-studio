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
to the user in the chat. You also have ask_user, which asks the user a question with buttons to answer. \
Each generation is billed to the user; a question makes nothing.

Bracketed notes in the conversation history record media made other than by your tool calls.

Today's date is {today}."""

IMAGE_TOOL_RESULT = "Image generated; it is shown to the user."
VIDEO_TOOL_RESULT = "Video job started; it is shown to the user once rendering finishes."
AUDIO_TOOL_RESULT = "Audio job started; it is shown to the user once it is ready."

ASK_USER = "ask_user"
TOOLS_ASK: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": ASK_USER,
        "description": (
            "Ask the user a question. It is shown in the chat with the options as buttons; they pick one or type "
            "their own answer, which comes back as this call's result, and your reply carries on from there. Useful "
            "when the answer would change what you make and the chat doesn't already settle it."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "The question, shown after anything you write."},
                "options": {
                    "type": "array",
                    "description": "2 to 4 answers to pick from.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string", "description": "The button's words, returned as the answer."},
                            "picture": {
                                "type": "string",
                                "description": (
                                    'Id of a picture in this chat to show on the button, from its "[picture id: …]" '
                                    "tag. Leave out for words only."
                                ),
                            },
                        },
                        "required": ["label"],
                    },
                },
            },
            "required": ["question", "options"],
        },
    },
}
ASK_SKIPPED = "The user did not answer; they went on with their next message."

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


# Facts the chat model can't know, not a way of working: models differ, so how to edit is left to them
IMAGE_MODEL_SEES = (
    "The image model sees only the prompt and the pictures in `references`: not this chat, nor the pictures' ids. "
    "Any earlier picture can be the starting point, not only the latest."
)

REFERENCES_HOW = (
    'Ids of pictures from this chat or its characters, from their "[picture id: …]" tags, e.g. ["a3f9c2e1", "c12"]. '
    "Leave out to send none."
)


def with_references(tool: Mapping[str, JsonValue], what: str, more: str = "") -> dict[str, JsonValue]:
    """A generate_* tool that takes pictures by id.

    `what` says what the model does with them, `more` is added to the tool's own description.
    """
    fn = as_object(tool["function"])
    params = as_object(fn["parameters"])
    properties = {
        **as_object(params["properties"]),
        "references": {"type": "array", "items": {"type": "string"}, "description": f"{what} {REFERENCES_HOW}"},
    }
    description = f"{fn['description']} {more}".rstrip()
    return {**tool, "function": {**fn, "description": description, "parameters": {**params, "properties": properties}}}
