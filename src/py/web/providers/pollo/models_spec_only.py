"""Labels and options of the models added from the spec alone, never run.

Ratios, lengths and resolutions live in the engine rows
(engine/video/spec_only.py, engine/image_spec_only.py).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from web.providers.pollo.models import ModelInfo, RefMode

_HAPPYWAN_REFS: RefMode = {
    "types": ["image", "video", "audio"],
    "max": 70,
    "limits": {"image": 50, "video": 10, "audio": 10},
}

SPEC_ONLY_MODEL_INFO: dict[str, ModelInfo] = {
    "klingv1": {
        "label": "Kling 1.0",
        "type": "img2vid",
        "options": ["image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "klingv15": {
        "label": "Kling 1.5",
        "type": "img2vid",
        "options": ["image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "klingv16": {
        "label": "Kling 1.6",
        "type": "img2vid",
        "options": ["image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "klingv2": {
        "label": "Kling 2.0",
        "type": "img2vid",
        "options": [],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "vidu15": {
        "label": "Vidu 1.5",
        "type": "img2vid",
        "options": ["seed", "image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "viduq1": {"label": "Vidu Q1", "type": "img2vid", "options": ["seed", "image_tail"]},
    "viduq2": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Vidu Q2",
        "type": "img2vid",
        "options": ["generate_audio", "seed", "refs"],
        "ref_mode": {"types": ["image"], "max": 3, "images_as_refs": True},
    },
    "viduq2turbo": {"label": "Vidu Q2 Turbo", "type": "img2vid", "options": ["generate_audio", "seed"]},
    "viduq2pro": {
        "label": "Vidu Q2 Pro",
        "type": "img2vid",
        "options": ["generate_audio", "seed", "image_tail", "refs"],
        "ref_mode": {"types": ["image", "video"], "max": 7, "limits": {"image": 4, "video": 2}},
    },
    "viduq3pro": {"label": "Vidu Q3 Pro", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "viduq3turbo": {"label": "Vidu Q3 Turbo", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "viduq4": {
        "label": "Vidu Q4",
        "type": "img2vid",
        "options": ["generate_audio", "seed", "refs"],
        "ref_mode": {"types": ["image", "audio"], "max": 18, "hide_options": ["seed"]},
    },
    "viduq3": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Vidu Q3",
        "type": "img2vid",
        "options": ["generate_audio", "refs"],
        "ref_mode": {"types": ["image"], "max": 7, "images_as_refs": True},
    },
    "viduq3mix": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Vidu Q3 Mix",
        "type": "img2vid",
        "options": ["generate_audio", "refs"],
        "ref_mode": {"types": ["image"], "max": 7, "images_as_refs": True},
    },
    "seedance10": {
        "label": "Seedance 1.0",
        "type": "img2vid",
        "options": ["seed", "image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "seedance10pro": {
        "label": "Seedance 1.0 Pro",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "seedance10profast": {
        "label": "Seedance 1.0 Pro Fast",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "seedance15pro": {
        "label": "Seedance 1.5 Pro",
        "type": "img2vid",
        "options": ["generate_audio", "seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "seedance25flash": {
        "label": "Seedance 2.5 Flash",
        "type": "img2vid",
        "options": ["generate_audio", "web_search", "seed", "image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 20, "limits": {"image": 10, "video": 5, "audio": 5}},
    },
    "seedance26": {
        "label": "Seedance 2.6",
        "type": "img2vid",
        "options": ["generate_audio", "web_search", "seed", "image_tail", "refs"],
        "ref_mode": {
            "types": ["image", "video", "audio"],
            "max": 50,
            "limits": {"image": 30, "video": 10, "audio": 10},
        },
    },
    "seedance26flash": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-19
        "label": "Seedance 2.6 Flash",
        "type": "img2vid",
        "options": ["generate_audio", "web_search", "seed", "image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 20, "limits": {"image": 10, "video": 5, "audio": 5}},
    },
    "seedance25cheap": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Seedance 2.5 Cheap",
        "type": "img2vid",
        "options": ["generate_audio", "image_tail", "refs"],
        "ref_mode": {
            "types": ["image", "video", "audio"],
            "max": 50,
            "limits": {"image": 30, "video": 10, "audio": 10},
        },
    },
    "pixverse2": {
        "label": "PixVerse 2",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "pixverse3": {
        "label": "PixVerse 3",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "pixverse35": {"label": "PixVerse 3.5", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "pixverse4": {"label": "PixVerse 4", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "pixverse45": {"label": "PixVerse 4.5", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "pixverse5": {"label": "PixVerse 5", "type": "img2vid", "options": ["seed", "image_tail"]},
    "pixverse55": {"label": "PixVerse 5.5", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "pixverse56": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "PixVerse 5.6",
        "type": "img2vid",
        "options": ["generate_audio", "seed", "refs"],
        "ref_mode": {"types": ["image"], "max": 7, "images_as_refs": True},
    },
    "pixverse6": {"label": "PixVerse 6", "type": "img2vid", "options": ["generate_audio", "seed", "image_tail"]},
    "minimaxh3fast": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "MiniMax H3 Fast",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 15, "limits": {"image": 9, "video": 3, "audio": 3}},
    },
    "minimaxh3maxturbo": {
        "label": "MiniMax H3 Max Turbo",
        "type": "img2vid",
        "options": ["image_tail"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "minimaxh3highspeed": {
        "label": "MiniMax H3 Highspeed",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 12, "limits": {"image": 9, "video": 3, "audio": 3}},
    },
    "minimaxh3lite": {
        "label": "MiniMax H3 Lite",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 12, "limits": {"image": 9, "video": 3, "audio": 3}},
    },
    "minimaxvideo01": {"label": "MiniMax Video-01", "type": "img2vid", "options": []},
    "minimaxvideo01live2d": {"label": "MiniMax Video-01 Live2D", "type": "img2vid", "options": []},
    "hailuo02": {"label": "Hailuo 02", "type": "img2vid", "options": ["image_tail"]},
    "hailuo23fast": {"label": "Hailuo 2.3 Fast", "type": "img2vid", "options": []},
    "lumaray16": {
        "label": "Luma Ray 1.6",
        "type": "img2vid",
        "options": ["image_tail"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "lumaray2": {
        "label": "Luma Ray 2",
        "type": "img2vid",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "lumaray2flash": {
        "label": "Luma Ray 2 Flash",
        "type": "img2vid",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "pika15": {
        "label": "Pika 1.5",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "pika20": {
        "label": "Pika 2.0",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "pika21": {
        "label": "Pika 2.1",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "pika22": {
        "label": "Pika 2.2",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "runwaygen3turbo": {"label": "Runway Gen-3 Turbo", "type": "img2vid", "options": ["seed", "image_tail"]},
    "runwaygen4turbo": {"label": "Runway Gen-4 Turbo", "type": "img2vid", "options": ["seed"]},
    "grokvideo": {
        "label": "Grok Imagine Video",
        "type": "img2vid",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "midjourneyvideo": {
        "label": "Midjourney Video",
        "type": "img2vid",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "pollo15": {"label": "Pollo 1.5", "type": "img2vid", "options": ["image_tail"]},
    "pollo16": {"label": "Pollo 1.6", "type": "img2vid", "options": ["seed", "image_tail"]},
    "pollocinema": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Pollo Cinema 1.0",
        "type": "img2vid",
        "options": ["generate_audio", "refs"],
        "ref_mode": {
            "types": ["image", "video", "audio"],
            "max": 50,
            "limits": {"image": 30, "video": 10, "audio": 10},
            "images_as_refs": True,
        },
    },
    "wan21": {"label": "Wan 2.1", "type": "img2vid", "options": ["seed"]},
    "wan22": {
        "label": "Wan 2.2",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan22flash": {"label": "Wan 2.2 Flash", "type": "img2vid", "options": ["seed"]},
    "wan22plus": {"label": "Wan 2.2 Plus", "type": "img2vid", "options": ["seed"]},
    "wan26flash": {
        "label": "Wan 2.6 Flash",
        "type": "img2vid",
        "options": ["generate_audio", "seed"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan27lora": {"label": "Wan 2.7 LoRA", "type": "img2vid", "options": ["seed"]},
    "wan22lora": {"label": "Wan 2.2 LoRA", "type": "img2vid", "options": ["seed"]},
    "happywan": {
        "label": "HappyWan",
        "type": "img2vid",
        "options": ["generate_audio", "image_tail", "refs"],
        "ref_mode": _HAPPYWAN_REFS,
    },
    "happywanprime": {
        "label": "HappyWan Prime",
        "type": "img2vid",
        "options": ["generate_audio", "image_tail", "refs"],
        "ref_mode": _HAPPYWAN_REFS,
    },
    "happyhorse10video": {
        "label": "HappyHorse 1.0",
        "type": "img2vid",
        "options": ["seed", "refs"],
        "ref_mode": {"types": ["image"], "max": 9},
    },
    "happyhorse11": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "HappyHorse 1.1",
        "type": "img2vid",
        "options": ["seed", "refs"],
        "ref_mode": {"types": ["image"], "max": 9},
    },
    "happyhorse15": {
        "hidden": "Pollo says it's currently unavailable (400)",  # probe 2026-12-07
        "label": "HappyHorse 1.5",
        "type": "img2vid",
        "options": ["seed", "refs"],
        "ref_mode": {"types": ["image"], "max": 9},
    },
    "hunyuan": {
        "label": "Hunyuan Video",
        "type": "img2vid",
        "options": ["generate_audio"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "veo2": {
        "label": "Veo 2",
        "type": "img2vid",
        "options": ["seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "veo3": {
        "label": "Veo 3",
        "type": "img2vid",
        "options": ["generate_audio", "seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "veo3fast": {
        "label": "Veo 3 Fast",
        "type": "img2vid",
        "options": ["generate_audio", "seed"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "geminiomni": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Gemini Omni 1.0",
        "type": "img2vid",
        "options": ["seed", "refs"],
        "ref_mode": {"types": ["image", "video"], "max": 7, "hide_options": ["seed"]},
    },
    "geminiomni11": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Gemini Omni 1.1",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video"], "max": 13},
    },
    "geminiomni12": {
        "label": "Gemini Omni 1.2",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video"], "max": 13},
    },
    "geminiomni12draft": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Gemini Omni 1.2 Draft",
        "type": "img2vid",
        "options": ["image_tail", "refs"],
        "ref_mode": {"types": ["image", "video"], "max": 13},
    },
    "flux3video": {
        "label": "Flux 3",
        "type": "img2vid",
        "options": ["generate_audio", "image_tail"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "magi2": {
        "label": "Magi 2",
        "type": "img2vid",
        "options": ["generate_audio", "image_tail", "refs"],
        "ref_mode": {"types": ["image", "video", "audio"], "max": 20, "limits": {"image": 10, "video": 5}},
    },
    "klingv4image": {
        "label": "Kling 4.0 Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "seedream40": {
        "label": "Seedream 4.0",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "seedream55": {"label": "Seedream 5.5", "type": "image", "options": ["images"]},
    "gptimage1": {
        "label": "GPT Image 1",
        "type": "image",
        "options": ["images"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "gptimage15": {
        "label": "GPT Image 1.5",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "gptimage2": {"label": "GPT Image 2", "type": "image", "options": ["images"]},
    "gptimage26": {"label": "GPT Image 2.6", "type": "image", "options": ["images"]},
    "grokimage": {
        "label": "Grok Imagine Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "midjourneyv7": {
        "label": "Midjourney v7",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "midjourneyv81": {
        "label": "Midjourney v8.1",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "polloimage16": {
        "label": "Pollo Image 1.6",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "polloimage2": {
        "label": "Pollo Image 2.0",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "pollocinemaimage": {
        "label": "Pollo Cinema Image 1.0",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan21image": {
        "label": "Wan 2.1 Image Edit",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan22flashimage": {
        "label": "Wan 2.2 Flash Image",
        "type": "image",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan22plusimage": {
        "label": "Wan 2.2 Plus Image",
        "type": "image",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan25image": {
        "label": "Wan 2.5 Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "wan27image": {
        "label": "Wan 2.7 Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "nanobanana": {
        "label": "Nano Banana",
        "type": "image",
        "options": ["images"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "nanobanana2lite": {
        "label": "Nano Banana 2 Lite",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "imagen3": {
        "label": "Imagen 3",
        "type": "image",
        "options": [],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "imagen4": {
        "label": "Imagen 4",
        "type": "image",
        "options": [],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "qwenimage": {
        "label": "Qwen Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Pollo says it's currently unavailable (400)",
    },
    "fluxdev": {
        "label": "Flux Dev",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "fluxdevlora": {
        "label": "Flux Dev LoRA",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "fluxschnell": {
        "label": "Flux Schnell",
        "type": "image",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "flux11pro": {
        "label": "Flux 1.1 Pro",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "flux11proultra": {
        "label": "Flux 1.1 Pro Ultra",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "flux3image": {
        "label": "Flux 3 Image",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "sd3": {
        "label": "Stable Diffusion 3",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "seedance25flashextend": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Seedance 2.5 Flash Extend",
        "type": "extend",
        "options": ["generate_audio", "seed"],
        "video_input": True,
    },
    "geminiomni12extend": {
        "label": "Gemini Omni 1.2 Extend",
        "type": "extend",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "geminiomni12edit": {
        "label": "Gemini Omni 1.2 Edit",
        "type": "video_edit",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "geminiomniflashedit": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Gemini Omni 1.0 Edit",
        "type": "video_edit",
        "options": [],
        "video_input": True,
    },
    "klingv4edit": {
        "label": "Kling 4.0 Edit",
        "type": "video_edit",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "elevenv4": {"label": "ElevenLabs v4", "type": "speech", "options": ["voice"]},
    "elevenv4turbo": {"label": "ElevenLabs v4 Turbo", "type": "speech", "options": ["voice"]},
    "sunov6": {
        "label": "Suno v6",
        "type": "music",
        "options": ["instrumental", "lyrics", "duration", "style_required"],
    },
    "sunov6mini": {
        "label": "Suno v6 Mini",
        "type": "music",
        "options": ["instrumental", "lyrics", "duration", "style_required"],
    },
    "sunov6wild": {
        "label": "Suno v6 Wild",
        "type": "music",
        "options": ["instrumental", "lyrics", "duration", "style_required"],
    },
    "runwayalephextend": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "Runway Gen-4 Aleph Extend",
        "type": "extend",
        "options": ["mode", "seed"],
        "modes": ["fast", "pro"],
        "video_input": True,
    },
    "videoreframe": {
        "label": "Video Reframe",
        "type": "reframe",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "speech2text": {
        "label": "Speech to Text",
        "type": "transcribe",
        "options": [],
        "clip_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "video2video": {
        "label": "Video to Video (styles)",
        "type": "video2video",
        "options": [],
        "video_input": True,
        "styles": True,
    },
    "frameinterpolation": {
        "label": "Frame Interpolation",
        "type": "interpolate",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "byteplusenhance": {
        "label": "ByteDance Video Enhance",
        "type": "upscale",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "byteplusenhancepro": {
        "hidden": "Not enabled for API access on this key (403)",  # probe 2026-12-07
        "label": "ByteDance Video Enhance Pro",
        "type": "upscale",
        "options": [],
        "video_input": True,
    },
    "byteplusenhanceai": {
        "label": "ByteDance Video Enhance AI",
        "type": "upscale",
        "options": [],
        "video_input": True,
        "hidden": "Not enabled for API access on this key (403)",
    },
    "klingv4longweb": {
        "label": "Kling 4.0 Long Image (web page)",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "klingv4longshop": {
        "label": "Kling 4.0 Long Image (product page)",
        "type": "image",
        "options": ["images"],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "cameraangle": {
        "label": "Camera Angle",
        "type": "image",
        "tool": "camera",
        "options": [],
        "hidden": "Not enabled for API access on this key (403)",
    },
    "topazimageupscale": {"label": "Topaz Image Upscale", "type": "image", "tool": "upscale", "options": []},
}
