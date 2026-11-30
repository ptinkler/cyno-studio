"""The system and title prompts and the tool schemas the chat model is given.

The tools are generate_* and create_*; this also has the helper that adds the `characters` argument.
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

TOOLS_CREATE_CHARACTER: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": "create_character",
        "description": "Save a character (person, creature, mascot…) from the most recent image(s) in the "
        "conversation, so later images keep their look: from then on their description and "
        "reference images are sent to the image model whenever they appear. Use it when the user "
        "asks to make, save or keep using a character from an image. It's kept in this chat; "
        "the user can save it for use in other chats. To revise a character already in this chat use "
        "update_character.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The character's name, as the user calls them."},
                "description": {
                    "type": "string",
                    "description": "Their appearance in detail, from the image: face, hair, build, "
                    "age, clothing, distinctive features, art style.",
                },
                "images": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 4,
                    "description": "How many of the most recent images show them (default 1: the latest).",
                },
            },
            "required": ["name", "description"],
        },
    },
}

TOOLS_CREATE_INSTRUCTION: dict[str, JsonValue] = {
    "type": "function",
    "function": {
        "name": "create_instruction",
        "description": "Save an instruction for this chat only, so it is sent to you verbatim as a system "
        "instruction on every future reply here (the user can save it to their library to use in other "
        "chats). Use it when the user asks you to remember how they want you to behave — a tone, a "
        "format, a persona, standing do's and don'ts — or to save the way you're working now as a preset. "
        "Write the content compact and self-contained, as direct instructions to yourself ('You are…', "
        "'Always…', 'Never…'), not as a summary of the conversation. It is added alongside whatever is already "
        "applied and takes effect from your next reply. To change one that exists, use update_instruction.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "A short name for the preset, e.g. 'Picture-book storyteller'.",
                },
                "content": {
                    "type": "string",
                    "description": "The instruction text, written to be sent to you word for word.",
                },
            },
            "required": ["name", "content"],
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
