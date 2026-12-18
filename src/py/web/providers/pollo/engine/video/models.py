"""Pollo's video models: the config row for each, and the endpoint a model is posted to."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from web.core.config import POLLO_GENERATION_BASE
from web.providers.pollo.engine.video.spec_only import SPEC_ONLY_VIDEO_MODELS

if TYPE_CHECKING:
    from web.providers.pollo.engine.video.types import VideoCfg, VideoRow

# Option lists several models share
_RES_480_720_1080: tuple[str, ...] = ("480p", "720p", "1080p")
_RES_720_1080: tuple[str, ...] = ("720p", "1080p")
_RES_480_720: tuple[str, ...] = ("480p", "720p")
_RES_540_720_1080: tuple[str, ...] = ("540p", "720p", "1080p")
_RES_480_720_1080_4K: tuple[str, ...] = ("480p", "720p", "1080p", "4K")
_RATIOS_WIDE_TALL: tuple[str, ...] = ("16:9", "9:16")
_RATIOS_SIX: tuple[str, ...] = ("16:9", "4:3", "1:1", "3:4", "9:16", "21:9")
_RATIOS_SIX_ADAPTIVE: tuple[str, ...] = ("16:9", "4:3", "1:1", "3:4", "9:16", "21:9", "adaptive")
_RATIOS_AUTO_SEVEN: tuple[str, ...] = ("auto", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
_LENGTHS_4_15: tuple[int, ...] = (4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
_LENGTHS_4_10: tuple[int, ...] = (4, 5, 6, 7, 8, 9, 10)
_LENGTHS_5_10: tuple[int, ...] = (5, 10)

# Config rows (introspected from the generator classes). Fields omitted here
# take the base defaults below.
_V1_VIDEO_DEFAULTS: VideoRow = {
    "VALID_LENGTHS": (),
    "VALID_RESOLUTIONS": (),
    "VALID_RATIOS": (),
    "DEFAULT_RESOLUTION": "",
    "DEFAULT_LENGTH": 5,
    "HAS_GENERATE_AUDIO": False,
    "HAS_WEB_SEARCH": False,
    "HAS_SEED": False,
    "HAS_IMAGE_TAIL": False,
    "HAS_REFS": False,
    "HAS_MODE": False,
    "HAS_NEGATIVE_PROMPT_AUDIO": False,
    "HAS_ASPECT_RATIO_ON_IMAGE": False,
    "REF_TYPES": ("image", "video", "audio"),
    "MAX_REFS": 0,
    "MAX_IMAGES": 0,  # video-edit: reference images sent as `images`
    "REF_HAS_SEED": True,
    "REF_HAS_GENERATE_AUDIO": True,  # a few refs branches take no generateAudio (Wan 2.6)
    "REF_VALID_LENGTHS": (),
    "REF_VALID_RESOLUTIONS": (),
    # dispatch + endpoint
    "builder": "generic",
    "endpoint": "video",
    # no image branch: a source image goes in as the only reference
    "IMAGE_AS_REF": False,
    # Kling post-processing flags (ignored by the generic builder)
    "RESOLUTION_IS_MODE": False,
    "MODE_ON_TEXT": True,
    "TEXT_TO_VIDEO": True,
    "IMAGE_TAIL_NEEDS_PRO": False,
    "NO_AUDIO_WITH_IMAGE_TAIL": False,
}

# Kling models share these base values (layered under each Kling row).
_KLING_BASE: VideoRow = {
    "PROVIDER": "kling-ai",
    "VALID_LENGTHS": _LENGTHS_5_10,
    "VALID_RATIOS": ("16:9", "9:16", "1:1"),
    "DEFAULT_RESOLUTION": "",
}

_UPSCALE_SCALES = ("original", "2x", "4x", "hd", "4K")
_UPSCALE_MODES = ("standard", "face", "denoise", "sharpen", "anime")

# model_id -> overrides of the defaults above (plus PROVIDER/MODEL)
CORE_VIDEO_MODELS: dict[str, VideoRow] = {
    "pollo20": {
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v2",
        "VALID_LENGTHS": _LENGTHS_5_10,
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "VALID_RATIOS": ("16:9", "9:16", "4:3", "3:4", "1:1"),
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
        "HAS_REFS": True,
        "REF_TYPES": ("image",),
        "MAX_REFS": 7,
        "REF_VALID_LENGTHS": (1, 2, 3, 4, 5, 6, 7, 8),
        "REF_VALID_RESOLUTIONS": ("540p", "720p", "1080p"),
    },
    "pollo25": {
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v2-5",
        "VALID_LENGTHS": (4, 5, 6, 7, 8, 9, 10, 11, 12, 15),
        "VALID_RESOLUTIONS": _RES_720_1080,
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_RESOLUTION": "720p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_MODE": True,
        "MODE_DEFAULT": "basic",
    },
    "pollo30": {
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v3-0",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": _RES_480_720_1080_4K,
        "VALID_RATIOS": _RATIOS_SIX_ADAPTIVE,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_MODE": True,
        "HAS_ASPECT_RATIO_ON_IMAGE": True,
        "MAX_REFS": 13,
        "MODE_PRO_RESOLUTIONS": ("1080p", "4K"),
    },
    "pollo30fast": {
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v3-0-fast",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": _RES_480_720,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_ASPECT_RATIO_ON_IMAGE": True,
        "MAX_REFS": 13,
        "REF_HAS_SEED": False,
    },
    "seedance20": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-0",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": _RES_480_720_1080_4K,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_ASPECT_RATIO_ON_IMAGE": True,
        "MAX_REFS": 15,
    },
    "seedance20fast": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-0-fast",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": _RES_480_720,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_ASPECT_RATIO_ON_IMAGE": True,
        "MAX_REFS": 15,
    },
    "seedance20mini": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-0-mini",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": _RES_480_720,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_ASPECT_RATIO_ON_IMAGE": True,
        "MAX_REFS": 15,
    },
    "seedance25": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-5",
        "VALID_LENGTHS": tuple(range(4, 31)),
        "VALID_RESOLUTIONS": _RES_480_720_1080_4K,  # 4K offered since (validation error, 2026-12-18)
        "VALID_RATIOS": _RATIOS_SIX_ADAPTIVE,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "MAX_REFS": 50,
        "DEFAULT_RATIO": "adaptive",
    },
    "seedance25draft": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-5-draft",
        "VALID_LENGTHS": tuple(range(4, 31)),
        "VALID_RESOLUTIONS": ("480p",),
        "VALID_RATIOS": _RATIOS_SIX_ADAPTIVE,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "MAX_REFS": 50,
        "DEFAULT_RATIO": "adaptive",
        "FORCE_RESOLUTION": "480p",
    },
    "minimaxh3": {
        "PROVIDER": "minimax",
        "MODEL": "minimax-h3",
        "VALID_LENGTHS": _LENGTHS_4_15,
        "VALID_RESOLUTIONS": ("480p", "768p", "2K"),
        "VALID_RATIOS": _RATIOS_AUTO_SEVEN,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "MAX_REFS": 15,
    },
    "minimaxh3max": {
        "PROVIDER": "minimax",
        "MODEL": "minimax-h3-max",
        "VALID_LENGTHS": (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15),
        "VALID_RESOLUTIONS": ("480p", "768p", "1080p"),
        "VALID_RATIOS": _RATIOS_AUTO_SEVEN,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "MAX_REFS": 12,
    },
    "wan27": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v2-7",
        "VALID_LENGTHS": tuple(range(2, 16)),
        "VALID_RESOLUTIONS": _RES_720_1080,
        "VALID_RATIOS": ("16:9", "1:1", "4:3", "3:4", "9:16"),
        "DEFAULT_RESOLUTION": "720p",
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "HAS_NEGATIVE_PROMPT_AUDIO": True,
        "MAX_REFS": 10,
    },
    "wan30": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v3-0",
        "VALID_LENGTHS": tuple(range(2, 31)),
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "VALID_RATIOS": ("adaptive", "16:9", "9:16", "4:3", "3:4", "1:1"),
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "REF_TYPES": ("image", "video", "audio", "file", "link"),
        "MAX_REFS": 22,
        "DEFAULT_RATIO": "adaptive",
    },
    "wan30prime": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v3-0-prime",
        "VALID_LENGTHS": tuple(range(2, 31)),
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "VALID_RATIOS": ("adaptive", "16:9", "9:16", "4:3", "3:4", "1:1"),
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "REF_TYPES": ("image", "video", "audio", "file", "link"),
        "MAX_REFS": 22,
        "DEFAULT_RATIO": "adaptive",
    },
    # --- Newer frontier models (added 2026-11) ---
    "sora2": {
        "PROVIDER": "openai",
        "MODEL": "sora-2",
        "VALID_LENGTHS": (4, 8, 12, 16, 20),
        "VALID_RESOLUTIONS": (),
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_LENGTH": 8,
    },
    "sora2pro": {
        "PROVIDER": "openai",
        "MODEL": "sora-2-pro",
        "VALID_LENGTHS": (4, 8, 12, 16, 20),
        "VALID_RESOLUTIONS": ("720p", "1024p", "1080p"),
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_RESOLUTION": "720p",
        "DEFAULT_LENGTH": 8,
    },
    "veo31": {
        "HAS_REFS": True,
        "MAX_REFS": 3,
        "REF_TYPES": ("image",),
        "PROVIDER": "google",
        "MODEL": "veo-3-1",
        "VALID_LENGTHS": (8,),
        "VALID_RESOLUTIONS": _RES_720_1080,
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_RESOLUTION": "720p",
        "DEFAULT_LENGTH": 8,
        "HAS_GENERATE_AUDIO": True,
        "HAS_IMAGE_TAIL": True,
    },
    "veo31fast": {
        "PROVIDER": "google",
        "MODEL": "veo-3-1-fast",
        "VALID_LENGTHS": (4, 6, 8),
        "VALID_RESOLUTIONS": ("720p", "1080p", "4K"),
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_RESOLUTION": "720p",
        "DEFAULT_LENGTH": 8,
        "HAS_GENERATE_AUDIO": True,
        "HAS_IMAGE_TAIL": True,
    },
    "veo31lite": {
        "PROVIDER": "google",
        "MODEL": "veo3-1-lite",
        "VALID_LENGTHS": (4, 6, 8),
        "VALID_RESOLUTIONS": _RES_720_1080,
        "VALID_RATIOS": _RATIOS_WIDE_TALL,
        "DEFAULT_RESOLUTION": "720p",
        "DEFAULT_LENGTH": 8,
        "HAS_IMAGE_TAIL": True,
    },
    "hailuo23": {
        "PROVIDER": "minimax",
        "MODEL": "hailuo-2-3",
        "VALID_LENGTHS": (6, 10),
        "VALID_RESOLUTIONS": ("768p", "1080p"),
        "VALID_RATIOS": (),
        "DEFAULT_RESOLUTION": "768p",
        "DEFAULT_LENGTH": 6,
    },
    "hailuo03": {
        "HAS_REFS": True,
        "MAX_REFS": 15,
        "PROVIDER": "minimax",
        "MODEL": "hailuo-03",
        "VALID_LENGTHS": tuple(range(4, 16)),
        "VALID_RESOLUTIONS": ("480p", "768p", "2K"),
        "VALID_RATIOS": _RATIOS_AUTO_SEVEN,
        "DEFAULT_RESOLUTION": "768p",
        "HAS_IMAGE_TAIL": True,
    },
    "pollo26": {
        "HAS_REFS": True,
        "REF_HAS_SEED": False,
        "MAX_REFS": 15,
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v2-6",
        "VALID_LENGTHS": tuple(range(4, 16)),
        "VALID_RESOLUTIONS": _RES_480_720_1080_4K,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
    },
    "pollo26fast": {
        "HAS_REFS": True,
        "REF_HAS_SEED": False,
        "MAX_REFS": 15,
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v2-6-fast",
        "VALID_LENGTHS": tuple(range(4, 16)),
        "VALID_RESOLUTIONS": _RES_480_720,
        "VALID_RATIOS": _RATIOS_SIX,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_WEB_SEARCH": True,
        "HAS_SEED": True,
        "HAS_IMAGE_TAIL": True,
    },
    "wan25": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v2-5",
        "VALID_LENGTHS": _LENGTHS_5_10,
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "VALID_RATIOS": ("16:9", "1:1", "4:3", "3:4", "9:16"),
        "DEFAULT_RESOLUTION": "720p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
    },
    "wan26": {
        "HAS_REFS": True,
        "REF_HAS_SEED": False,
        "REF_HAS_GENERATE_AUDIO": False,
        "REF_VALID_LENGTHS": (5, 10),
        "MAX_REFS": 3,
        "REF_TYPES": ("video",),
        "PROVIDER": "alibaba",
        "MODEL": "wan-v2-6",
        "VALID_LENGTHS": _LENGTHS_5_10,
        "VALID_RESOLUTIONS": _RES_720_1080,
        "VALID_RATIOS": ("1:1", "4:3", "3:4", "16:9", "9:16"),
        "DEFAULT_RESOLUTION": "720p",
        "HAS_GENERATE_AUDIO": True,
        "HAS_SEED": True,
    },
    "grokvideo15": {
        "PROVIDER": "xai",
        "MODEL": "grok-imagine-video-1-5",
        "VALID_LENGTHS": tuple(range(1, 16)),
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "VALID_RATIOS": (),
        "DEFAULT_RESOLUTION": "720p",
    },
    # Kling video: reuses the generic payload, then remaps the resolution
    # tier to a mode and applies end-frame rules
    "klingv21": {
        "MODEL": "kling-v2-1",
        "VALID_RESOLUTIONS": ("std", "pro"),
        "RESOLUTION_IS_MODE": True,
        "TEXT_TO_VIDEO": False,
        "builder": "kling",
    },
    "klingv21master": {"MODEL": "kling-v2-1-master", "builder": "kling"},
    "klingv25turbo": {
        "MODEL": "kling-v2-5-turbo",
        "VALID_RESOLUTIONS": ("std", "pro"),
        "HAS_IMAGE_TAIL": True,
        "RESOLUTION_IS_MODE": True,
        "MODE_ON_TEXT": False,
        "IMAGE_TAIL_NEEDS_PRO": True,
        "builder": "kling",
    },
    "klingvideoo1": {"MODEL": "kling-video-o1", "HAS_IMAGE_TAIL": True, "builder": "kling", "HAS_REFS": True},
    "klingv26": {
        "MODEL": "kling-v2-6",
        "HAS_IMAGE_TAIL": True,
        "HAS_GENERATE_AUDIO": True,
        "NO_AUDIO_WITH_IMAGE_TAIL": True,
        "builder": "kling",
    },
    "klingv3": {
        "MODEL": "kling-v3",
        "VALID_LENGTHS": tuple(range(3, 16)),
        "VALID_RESOLUTIONS": ("std", "pro", "4K"),
        "HAS_IMAGE_TAIL": True,
        "HAS_GENERATE_AUDIO": True,
        "RESOLUTION_IS_MODE": True,
        "builder": "kling",
    },
    "klingv3turbo": {
        "MODEL": "kling-v3-turbo",
        "VALID_LENGTHS": tuple(range(3, 16)),
        "VALID_RESOLUTIONS": _RES_720_1080,
        "builder": "kling",
    },
    "klingv3omni": {
        "MODEL": "kling-v3-omni",
        "VALID_LENGTHS": tuple(range(3, 16)),
        "VALID_RESOLUTIONS": ("std", "pro", "4K"),
        "HAS_IMAGE_TAIL": True,
        "HAS_GENERATE_AUDIO": True,
        "RESOLUTION_IS_MODE": True,
        "HAS_REFS": True,  # reference-to-video: image/video refs, [@name] mentions
        "REF_TYPES": ("image", "video"),  # no audio voice ref on Omni (docs 2026-11)
        "MAX_REFS": 7,
        "builder": "kling",
    },
    "klingv4": {
        "MODEL": "kling-v4",
        "VALID_LENGTHS": tuple(range(3, 31)),
        "VALID_RESOLUTIONS": _RES_720_1080,  # real resolutions, not std/pro tiers
        "VALID_RATIOS": ("21:9", "16:9", "9:16", "1:1", "adaptive"),
        "DEFAULT_RESOLUTION": "720p",
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,  # reference-to-video: image/video/audio refs, [@name] mentions
        "MAX_REFS": 15,
        "builder": "kling",
    },
    "klingv4flash": {
        "MODEL": "kling-v4-flash",
        "VALID_LENGTHS": tuple(range(3, 21)),
        "VALID_RESOLUTIONS": ("720p",),
        "VALID_RATIOS": ("21:9", "16:9", "9:16", "1:1", "adaptive"),
        "DEFAULT_RESOLUTION": "720p",
        "HAS_IMAGE_TAIL": True,
        "HAS_REFS": True,
        "REF_TYPES": ("image", "video"),  # audio voice refs unsupported by Flash (docs 2026-11)
        "MAX_REFS": 15,
        "builder": "kling",
    },
    "seedance25extend": {
        "PROVIDER": "bytedance",
        "MODEL": "seedance-2-5",
        "endpoint": "video-extend",
        "VALID_LENGTHS": tuple(range(4, 31)),
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "DEFAULT_RESOLUTION": "480p",
        "HAS_SEED": True,
        "HAS_GENERATE_AUDIO": True,
        "builder": "extend",
    },
    # Video-extend models (added 2026-11): continue a source video instead of
    # animating an image. All take the `_extend_payload` shape (video + prompt +
    # duration + resolution, plus generateAudio/seed where offered). Sora 2's and
    # Runway's extend endpoints use a different request shape and are left out.
    "pollov2extender": {
        "PROVIDER": "pollo-ai",
        "MODEL": "pollo-v2-extender",
        "endpoint": "video-extend",
        "VALID_LENGTHS": _LENGTHS_4_10,
        "VALID_RESOLUTIONS": _RES_540_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "builder": "extend",
    },
    "geminiomniextend": {
        "PROVIDER": "google",
        "MODEL": "gemini-omni-1-1-flash",
        "endpoint": "video-extend",
        "VALID_LENGTHS": _LENGTHS_4_10,
        "VALID_RESOLUTIONS": ("360p", "720p", "1080p", "4K"),
        "DEFAULT_RESOLUTION": "720p",
        "builder": "extend",
    },
    "flux3extend": {
        "PROVIDER": "flux",
        "MODEL": "flux-3",
        "endpoint": "video-extend",
        "VALID_LENGTHS": _LENGTHS_4_10,
        "VALID_RESOLUTIONS": _RES_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "HAS_GENERATE_AUDIO": True,
        "builder": "extend",
    },
    "viduq2proextend": {
        "PROVIDER": "vidu",
        "MODEL": "viduq2-pro",
        "endpoint": "video-extend",
        "VALID_LENGTHS": _LENGTHS_4_10,
        "VALID_RESOLUTIONS": _RES_540_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "builder": "extend",
    },
    "viduq2turboextend": {
        "PROVIDER": "vidu",
        "MODEL": "viduq2-turbo",
        "endpoint": "video-extend",
        "VALID_LENGTHS": _LENGTHS_4_10,
        "VALID_RESOLUTIONS": _RES_540_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "builder": "extend",
    },
    # Video-edit models (added 2026-11): edit a source video from a text
    # instruction (`video` and `prompt` are both required). Minimal shape —
    # {video, prompt} plus a resolution where the model offers one; images/seed/
    # audio refinements are left for a later pass.
    "wanedit27": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v2-7",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": _RES_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "builder": "edit",
    },
    "wanedit30": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v3-0",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "MAX_IMAGES": 10,
        "builder": "edit",
    },
    "wanedit30prime": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-v3-0-prime",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "MAX_IMAGES": 10,
        "builder": "edit",
    },
    "geminiomniedit": {
        "PROVIDER": "google",
        "MODEL": "gemini-omni-1-1-flash",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": ("360p", "720p", "1080p", "4K"),
        "DEFAULT_RESOLUTION": "720p",
        "builder": "edit",
    },
    "happyhorse10": {
        "PROVIDER": "alibaba",
        "MODEL": "happyhorse-1-0",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": _RES_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "builder": "edit",
    },
    "viduq2proedit": {
        "PROVIDER": "vidu",
        "MODEL": "viduq2-pro",
        "endpoint": "video-edit",
        "VALID_RESOLUTIONS": _RES_540_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "MAX_IMAGES": 4,
        "builder": "edit",
    },
    "runwayalephedit": {
        "PROVIDER": "runway",
        "MODEL": "runway-gen-4-aleph",
        "endpoint": "video-edit",
        "builder": "edit",
    },
    "wananimatemix": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-2-2-animate-mix",
        "endpoint": "motion",
        "HAS_MODE": True,
        "DEFAULT_MODE": "std",
        "builder": "motion",
    },
    # Motion / act (added 2026-11): a reference image animated by the motion of a
    # source video. Wan 2.2 Animate Mix is one of them;
    # the MODEL_INFO "type": "motion" sets the tag and submit routing.
    "wananimatemove": {
        "PROVIDER": "alibaba",
        "MODEL": "wan-2-2-animate-move",
        "endpoint": "motion",
        "HAS_MODE": True,
        "DEFAULT_MODE": "std",
        "builder": "motion",
    },
    "klingmotion26": {
        "PROVIDER": "kling-ai",
        "MODEL": "kling-v2-6",
        "endpoint": "motion",
        "HAS_MODE": True,
        "DEFAULT_MODE": "std",
        "builder": "motion",
    },
    "klingmotion3": {
        "PROVIDER": "kling-ai",
        "MODEL": "kling-v3",
        "endpoint": "motion",
        "HAS_MODE": True,
        "DEFAULT_MODE": "std",
        "builder": "motion",
    },
    "actionimitation": {
        "PROVIDER": "pollo-ai",
        "MODEL": "action-imitation",
        "endpoint": "motion",
        "builder": "motion",
    },
    "actionimitationv2": {
        "PROVIDER": "pollo-ai",
        "MODEL": "action-imitation-v2",
        "endpoint": "motion",
        "builder": "motion",
    },
    "runwayacttwo": {
        "PROVIDER": "runway",
        "MODEL": "runway-act-two",
        "endpoint": "motion",
        "builder": "motion",
    },
    # Video upscale (added 2026-11): {video, scale (+mode)}. The resolution
    # picker carries Pollo's `scale`; Pollo's own endpoint has no provider/model
    # segment, so it sets V1_URL.
    "pollovideoupscale": {
        "V1_URL": f"{POLLO_GENERATION_BASE}/upscale",
        "VALID_RESOLUTIONS": _UPSCALE_SCALES,
        "DEFAULT_RESOLUTION": "2x",
        "MODES": _UPSCALE_MODES,
        "builder": "upscale",
    },
    "topazvideoupscale": {
        "PROVIDER": "topaz",
        "MODEL": "topaz-video-upscale",
        "endpoint": "upscale",
        "VALID_RESOLUTIONS": _UPSCALE_SCALES,
        "DEFAULT_RESOLUTION": "2x",
        "MODES": _UPSCALE_MODES,
        "builder": "upscale",
    },
    # Video tools (added 2026-11): source video in, video out. Like upscale, the
    # resolution picker carries the one choice (output format / subtitle language).
    "videobgremove": {
        "V1_URL": f"{POLLO_GENERATION_BASE}/video-background-remove",
        "VALID_RESOLUTIONS": ("webm", "mov"),
        "DEFAULT_RESOLUTION": "webm",
        "builder": "bgremove",
    },
    "videosubtitleremove": {
        "V1_URL": f"{POLLO_GENERATION_BASE}/video-subtitle-remove",
        "VALID_RESOLUTIONS": ("en", "zh", "all", "ja", "ko", "ar"),
        "DEFAULT_RESOLUTION": "en",
        "MODES": ("standard", "advanced"),
        "builder": "subtitle",
    },
    # Face swap: the source video plus one face image (first_frame).
    "faceswap": {
        "V1_URL": f"{POLLO_GENERATION_BASE}/face-swap",
        "builder": "faceswap",
    },
    # Lip-sync (added 2026-11): drive a reference image (a portrait) with an
    # audio track. Shape {image, audio} (+prompt, +resolution where offered).
    "omnihuman": {
        "PROVIDER": "bytedance",
        "MODEL": "omnihuman",
        "endpoint": "lipsync",
        "builder": "lipsync",
    },
    "omnihuman15": {
        "PROVIDER": "bytedance",
        "MODEL": "omnihuman-v1-5",
        "endpoint": "lipsync",
        "builder": "lipsync",
    },
    "hedracharv3": {
        "PROVIDER": "hedra",
        "MODEL": "hedra-character-v3",
        "endpoint": "lipsync",
        "VALID_RESOLUTIONS": ("540p", "720p"),
        "DEFAULT_RESOLUTION": "540p",
        "builder": "lipsync",
    },
    "h3lipsync": {
        "PROVIDER": "pollo-ai",
        "MODEL": "h3-lipsync",
        "endpoint": "lipsync",
        "VALID_RESOLUTIONS": _RES_480_720_1080,
        "DEFAULT_RESOLUTION": "720p",
        "NEEDS_PROMPT": True,
        "builder": "lipsync",
    },
}
VIDEO_MODELS: dict[str, VideoRow] = {**CORE_VIDEO_MODELS, **SPEC_ONLY_VIDEO_MODELS}


def cfg(model_id: str) -> VideoCfg:
    """Return default and model-specific settings for a video model."""
    row = VIDEO_MODELS[model_id]
    base = {**_V1_VIDEO_DEFAULTS}
    if row.get("builder") == "kling":
        base.update(_KLING_BASE)
    # The defaults supply every key a row leaves out.
    return cast("VideoCfg", {**base, **row})


def video_model_url(model_id: str) -> str:
    """Return the generation endpoint for a video model."""
    c = cfg(model_id)
    if v1_url := c.get("V1_URL"):
        return v1_url
    return f"{POLLO_GENERATION_BASE}/{c.get('PROVIDER', '')}/{c.get('MODEL', '')}/{c['endpoint']}"
