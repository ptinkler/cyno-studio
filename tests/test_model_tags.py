"""Capability tags: the uniform derivation (model_tags.tags_for).

Also that the catalogue attaches them to every model it assembles.
"""

import pytest

from web.chat import catalogue
from web.core.metadata import current_tenant, reset_tenant, set_tenant
from web.providers.model_tags import tags_for
from web.types import ModelEntry

pytestmark = pytest.mark.no_tenant


class TestVideoTags:
    """Tests for video tags."""

    def test_pollo_img2vid_with_audio_and_tail(self) -> None:
        """Test that pollo img2vid with audio and tail."""
        m: ModelEntry = {"type": "img2vid", "generate_audio": True, "frame_images": ["first_frame", "last_frame"]}
        assert tags_for("video", m) == ["img2vid", "text2vid", "first_last", "audio"]

    def test_pollo_model_needing_an_image_is_not_text2vid(self) -> None:
        """A Pollo model with no text-to-video branch loses the Text→Video tag."""
        m: ModelEntry = {"type": "img2vid", "needs_image": True, "frame_images": ["first_frame"]}
        assert tags_for("video", m) == ["img2vid"]

    def test_pollo_motion_models_are_not_img2vid(self) -> None:
        # the first_frame is a reference image, not "animate this image"
        """Test that pollo motion models are not img2vid."""
        m: ModelEntry = {"type": "motion", "frame_images": ["first_frame"]}
        assert tags_for("video", m) == ["motion"]

    def test_pollo_ref_and_extend(self) -> None:
        """Test that pollo ref and extend."""
        assert tags_for("video", {"type": "ref"}) == ["ref2vid"]
        assert tags_for("video", {"type": "extend"}) == ["video_extend"]

    def test_pollo_video_edit(self) -> None:
        """Test that pollo video edit."""
        assert tags_for("video", {"type": "video_edit", "frame_images": []}) == ["video_edit"]

    def test_pollo_upscale(self) -> None:
        """Test that pollo upscale."""
        assert tags_for("video", {"type": "upscale", "frame_images": []}) == ["upscale"]

    def test_pollo_lipsync(self) -> None:
        # lip sync: the first_frame is the portrait, driven by audio — not img2vid
        """Test that pollo lipsync."""
        assert tags_for("video", {"type": "lipsync", "frame_images": ["first_frame"]}) == ["lipsync"]

    def test_pollo_video_tools(self) -> None:
        """Test that pollo video tools."""
        for typ, tag in (
            ("bgremove", "bg_remove"),
            ("subtitle_remove", "subtitle_remove"),
            ("faceswap", "face_swap"),
            ("reframe", "reframe"),
            ("interpolate", "interpolate"),
            ("video2video", "restyle"),
        ):
            assert tags_for("video", {"type": typ, "frame_images": ["first_frame"]}) == [tag]

    def test_image_tool(self) -> None:
        """Test that image tool."""
        assert tags_for("image", {"tool": "upscale"}) == ["tools"]

    def test_pollo_audio(self) -> None:
        """Test that pollo audio."""
        assert tags_for("audio", {"type": "speech"}) == ["tts"]
        assert tags_for("audio", {"type": "music"}) == ["music"]
        assert tags_for("audio", {"type": "transcribe"}) == ["stt"]

    def test_venice_families(self) -> None:
        """Test that venice families."""
        assert tags_for("video", {"family": "motion"}) == ["motion"]
        assert tags_for("video", {"family": "upscale"}) == ["upscale"]
        assert tags_for("video", {"family": "reference", "reference_images": True}) == ["ref2vid"]
        assert tags_for("video", {"family": "frames", "frame_images": ["first_frame", "last_frame"]}) == [
            "img2vid",
            "first_last",
        ]

    def test_venice_standard_text_and_image(self) -> None:
        """Test that venice standard text and image."""
        assert tags_for("video", {"family": "standard", "frame_images": ["first_frame"]}) == ["text2vid", "img2vid"]

    def test_openrouter_video_infers_from_modalities(self) -> None:
        """Test that openrouter video infers from modalities."""
        assert tags_for("video", {"input_modalities": ["text", "image"]}) == ["img2vid", "text2vid"]
        assert tags_for("video", {"input_modalities": ["text"]}) == ["text2vid"]


class TestImageAndTextTags:
    """Tests for image and text tags."""

    def test_image_edit_vs_text_only(self) -> None:
        """Test that image edit vs text only."""
        assert tags_for("image", {"input_modalities": ["text", "image"]}) == ["text2img", "image_edit"]
        assert tags_for("image", {"input_modalities": ["text"], "conversational": True}) == ["text2img", "image_edit"]
        assert tags_for("image", {"input_modalities": ["text"]}) == ["text2img"]

    def test_image_tools(self) -> None:
        """Test that image tools."""
        assert tags_for("image", {"tool": "faceSwap"}) == ["tools"]

    def test_text_vision_and_functions(self) -> None:
        """Test that text vision and functions."""
        assert tags_for("text", {"input_modalities": ["text", "image"], "supports_tools": True}) == [
            "vision",
            "functions",
        ]
        assert tags_for("text", {"input_modalities": ["text"]}) == []


def test_catalogue_attaches_tags_to_every_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """get_models() tags each model, regardless of which provider produced it."""

    class FakeProvider:
        NAME = "fake"

        def is_configured(self) -> bool:
            return True

        def list_models(self, kind: str, *, refresh: bool = False) -> list[ModelEntry]:
            if kind == "video":
                return [{"id": "fake/v", "name": "V", "type": "img2vid", "generate_audio": True}]
            if kind == "image":
                return [{"id": "fake/i", "name": "I", "input_modalities": ["text", "image"]}]
            return [{"id": "fake/t", "name": "T", "input_modalities": ["text"], "supports_tools": True}]

    monkeypatch.setattr(catalogue, "PROVIDERS", (FakeProvider(),))
    try:
        data = catalogue.get_models(refresh=True)
        assert data.get("video", [])[0]["tags"] == ["img2vid", "text2vid", "audio"]
        assert data.get("image", [])[0]["tags"] == ["text2img", "image_edit"]
        assert data.get("text", [])[0]["tags"] == ["functions"]
    finally:
        # get_models() caches module-side; drop the fake data so it can't leak
        catalogue.clear_models()


def test_each_user_gets_their_own_catalogue(monkeypatch: pytest.MonkeyPatch) -> None:
    """The catalogue is built from the requesting user's provider keys.

    So it must be cached per user: one user's list must never be served to another.
    """
    seen: list[str | None] = []

    class PerKeyProvider:
        """Stands in for a provider that lists nothing without a key."""

        NAME = "fake"

        def is_configured(self) -> bool:
            return True

        def list_models(self, kind: str, *, refresh: bool = False) -> list[ModelEntry]:
            seen.append(current_tenant())
            if kind != "image" or current_tenant() != "has-key":
                return []
            return [{"id": "fake/i", "name": "I", "input_modalities": ["text"]}]

    monkeypatch.setattr(catalogue, "PROVIDERS", (PerKeyProvider(),))
    try:
        for tenant, expected in (("no-key", []), ("has-key", ["fake/i"]), ("no-key", [])):
            token = set_tenant(tenant)
            try:
                assert [m["id"] for m in catalogue.get_models().get("image", [])] == expected
            finally:
                reset_tenant(token)
        # The keyless user's empty list was cached, then served again from cache
        assert seen.count("no-key") == 4  # four kinds, listed once; the repeat was a cache hit
    finally:
        catalogue.clear_models()


def test_ref_mode_models_are_tagged_for_references_and_video_refs() -> None:
    """Test that ref mode models are tagged for references and video refs."""
    video_ref: ModelEntry = {
        "type": "img2vid",
        "frame_images": ["first_frame"],
        "ref_mode": {"types": ["image", "video"]},
    }
    image_ref: ModelEntry = {"type": "img2vid", "frame_images": ["first_frame"], "ref_mode": {"types": ["image"]}}
    assert {"ref2vid", "video_refs"} <= set(tags_for("video", video_ref))
    tags = tags_for("video", image_ref)
    assert "ref2vid" in tags
    assert "video_refs" not in tags
