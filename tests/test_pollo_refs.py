"""Reference-to-video (refs branch).

Covers the named refs list a ref_mode model gets, how attachments map to [@name] handles with per-type caps,
and the submit path that uploads each ref and routes to Pollo's reference-to-video branch.
"""

import json
import types
from pathlib import Path
from typing import TYPE_CHECKING, cast

import httpx2
import pytest

import web.providers.pollo as pollo
from tests.jsonpath import rows, text
from web.chat.catalogue import RefMode
from web.chat.turn import Turn
from web.core.metadata.models import ChatMessage
from web.jsonutil import as_object
from web.providers import VideoRequest
from web.providers.pollo import catalogue as pollo_catalogue
from web.providers.pollo import engine as eng
from web.providers.pollo import tasks as pollo_tasks
from web.providers.pollo import uploads as pollo_uploads
from web.providers.pollo.engine import PolloGenerator

if TYPE_CHECKING:
    from web.providers.pollo.engine._shared import Payload
    from web.types import JsonValue

pytestmark = pytest.mark.no_tenant


def _user(*media: tuple[str, str]) -> ChatMessage:
    """A user message whose media is (kind, file) pairs, in order."""
    return ChatMessage(role="user", media_json=json.dumps([{"kind": k, "file": f} for k, f in media]))


class TestRefItems:
    """Turn.build_ref_items only touches self._last_user(), so a stub drives it."""

    def _items(self, ref_mode: RefMode, user: ChatMessage) -> list[dict[str, str]]:
        stub = cast("Turn", types.SimpleNamespace(_last_user=lambda: user))
        return Turn.build_ref_items(stub, ref_mode)

    def test_names_by_type_and_order(self) -> None:
        """Test that names by type and order."""
        rm: RefMode = {"types": ["image", "video", "audio"], "max": 15}
        items = self._items(rm, _user(("video", "v1.mp4"), ("image", "a.png"), ("image", "b.png")))
        assert items == [
            {"file": "v1.mp4", "name": "video1", "type": "video"},
            {"file": "a.png", "name": "image1", "type": "image"},
            {"file": "b.png", "name": "image2", "type": "image"},
        ]

    def test_per_type_cap_drops_overflow(self) -> None:
        # Kling 3.0 Omni: at most 1 video, 4 images.
        """Test that per type cap drops overflow."""
        rm: RefMode = {"types": ["image", "video"], "max": 7, "limits": {"image": 4, "video": 1}}
        items = self._items(rm, _user(("video", "v1.mp4"), ("video", "v2.mp4"), ("image", "a.png")))
        names = [i["name"] for i in items]
        assert "video1" in names
        assert "video2" not in names
        assert "image1" in names

    def test_disallowed_type_excluded(self) -> None:
        # Flash takes no audio refs.
        """Test that disallowed type excluded."""
        rm: RefMode = {"types": ["image", "video"], "max": 15}
        items = self._items(rm, _user(("audio", "a.mp3"), ("image", "i.png")))
        assert [i["type"] for i in items] == ["image"]

    def test_total_max_caps_list(self) -> None:
        """Test that total max caps list."""
        rm: RefMode = {"types": ["image"], "max": 2}
        items = self._items(rm, _user(("image", "a.png"), ("image", "b.png"), ("image", "c.png")))
        assert len(items) == 2


class TestSubmitRefBranch:
    """Tests for submit ref branch."""

    def test_ref_items_route_to_refs_branch(
        self, monkeypatch: pytest.MonkeyPatch, provider_keys: dict[str, str | None]
    ) -> None:
        """Test that ref items route to refs branch."""
        provider_keys["pollo"] = "K"

        def fake_upload(path: Path, what: str = "image") -> str:
            return f"https://h/{'vid' if what == 'video' else 'img'}/{path.name}"

        monkeypatch.setattr(pollo_uploads, "upload", fake_upload)
        captured: dict[str, Payload] = {}

        def fake_submit(gen: PolloGenerator) -> str:
            captured["p"] = gen.get_payload()
            return "task1"

        monkeypatch.setattr(pollo_tasks, "submit_task", fake_submit)
        job = pollo.submit_video(
            VideoRequest(
                "pollo/klingv4",
                "replace [@video1] with [@image1]",
                duration=5,
                ref_items=[
                    {"path": Path("/x/v.mp4"), "name": "video1", "type": "video"},
                    {"path": Path("/x/i.png"), "name": "image1", "type": "image"},
                ],
            )
        )
        assert job["id"] == "pollo:task1"
        refs = rows(captured["p"]["input"], "refs")
        assert [text(r, "name") for r in refs] == ["video1", "image1"]
        assert text(refs[0], "url").startswith("https://h/vid/")
        assert text(refs[1], "url").startswith("https://h/img/")
        assert "image" not in captured["p"]["input"]  # refs branch, not image-to-video

    def test_empty_ref_items_use_normal_branch(
        self, monkeypatch: pytest.MonkeyPatch, provider_keys: dict[str, str | None]
    ) -> None:
        # No refs -> falls through to the plain image/text path (first_frame).
        """Test that empty ref items use normal branch."""
        provider_keys["pollo"] = "K"

        def fake_submit(gen: PolloGenerator) -> str:
            assert gen.get_payload()
            return "task2"

        monkeypatch.setattr(pollo_tasks, "submit_task", fake_submit)
        job = pollo.submit_video(VideoRequest("pollo/klingv4", "a fox runs", duration=5, ref_items=[]))
        assert job["id"] == "pollo:task2"


def test_list_video_models_surfaces_ref_mode(provider_keys: dict[str, str | None]) -> None:
    """Test that list video models surfaces ref mode."""
    provider_keys["pollo"] = "K"
    by_id = {m["id"]: m for m in pollo.list_models("video")}
    assert as_object(by_id["pollo/klingv4"]["ref_mode"])["limits"] == {"image": 10, "video": 5, "audio": 3}
    assert as_object(by_id["pollo/klingv4flash"]["ref_mode"])["types"] == ["image", "video"]
    # A non-refs model carries ref_mode: None.
    assert by_id["pollo/klingv3turbo"]["ref_mode"] is None


def test_video_edit_sends_reference_pictures_as_images(
    monkeypatch: pytest.MonkeyPatch, provider_keys: dict[str, str | None]
) -> None:
    """An edit model that takes pictures gets them uploaded and sent as `images`."""
    provider_keys["pollo"] = "K"

    def fake_upload(path: Path, what: str = "image") -> str:
        return f"https://h/{what}/{path.name}"

    monkeypatch.setattr(pollo_uploads, "upload", fake_upload)
    captured: dict[str, Payload] = {}

    def fake_submit(gen: PolloGenerator) -> str:
        captured["p"] = gen.get_payload()
        return "task3"

    monkeypatch.setattr(pollo_tasks, "submit_task", fake_submit)
    pollo.submit_video(
        VideoRequest(
            "pollo/wanedit30",
            "dress her in [the red coat]",
            source_video=Path("/x/src.mp4"),
            refs=[Path("/x/coat.png"), Path("/x/hat.png")],
        )
    )
    assert captured["p"]["input"]["images"] == ["https://h/image/coat.png", "https://h/image/hat.png"]


def test_edit_images_are_capped_and_dropped_where_not_taken() -> None:
    """Vidu Q2 Pro Edit takes four pictures; Gemini Omni Edit takes none."""
    pics: list[JsonValue] = [f"https://h/{n}.png" for n in range(6)]
    capped = eng.video_payload("viduq2proedit", prompt="p", image_url=None, video_url="https://v/s.mp4", images=pics)
    assert capped["input"]["images"] == pics[:4]
    none = eng.video_payload("geminiomniedit", prompt="p", image_url=None, video_url="https://v/s.mp4", images=pics)
    assert "images" not in none["input"]


def test_catalogue_marks_edit_pictures_and_refs_only_models(provider_keys: dict[str, str | None]) -> None:
    """Edit models with pictures say how many; refs-only models send every image as a ref."""
    provider_keys["pollo"] = "K"
    by_id = {m["id"]: m for m in pollo.list_models("video")}
    assert (by_id["pollo/klingv4edit"]["reference_images"], by_id["pollo/klingv4edit"]["max_refs"]) == (True, 10)
    assert by_id["pollo/geminiomniedit"]["reference_images"] is False
    assert as_object(by_id["pollo/viduq3"]["ref_mode"])["images_as_refs"] is True


def test_runway_aleph_extend_takes_mode_and_pictures_but_no_length() -> None:
    """Aleph extends with a mode and up to four pictures; it has no duration or resolution."""
    pics: list[JsonValue] = [f"https://h/{n}.png" for n in range(5)]
    body = eng.video_payload(
        "runwayalephextend", prompt="", image_url=None, video_url="https://v/s.mp4", mode="pro", images=pics
    )
    assert body == {"input": {"video": "https://v/s.mp4", "mode": "pro", "images": pics[:4]}}


def test_reframe_sends_the_chosen_shape(monkeypatch: pytest.MonkeyPatch, provider_keys: dict[str, str | None]) -> None:
    """Reframing takes no prompt and sends the composer's aspect ratio as the new shape."""
    provider_keys["pollo"] = "K"
    captured: dict[str, Payload] = {}

    def fake_upload(path: Path, what: str = "image") -> str:
        return f"https://h/{what}/{path.name}"

    def fake_submit(gen: PolloGenerator) -> str:
        captured["p"] = gen.get_payload()
        return "task4"

    monkeypatch.setattr(pollo_uploads, "upload", fake_upload)

    monkeypatch.setattr(pollo_tasks, "submit_task", fake_submit)
    pollo.submit_video(
        VideoRequest("pollo/videoreframe", "", source_video=Path("/x/src.mp4"), aspect_ratio="1:1", resolution="1080p")
    )
    assert captured["p"] == {"input": {"video": "https://h/video/src.mp4", "aspectRatio": "1:1", "resolution": "1080p"}}


def test_frame_interpolation_sends_the_picked_frame_rate() -> None:
    """The frame rate rides the resolution picker as "N fps"; an unknown pick falls back to 60."""
    url = "https://v/s.mp4"
    body = eng.video_payload("frameinterpolation", prompt="", image_url=None, video_url=url, resolution="24 fps")
    assert body == {"input": {"video": url, "fps": 24}}
    body = eng.video_payload("frameinterpolation", prompt="", image_url=None, video_url=url, resolution="4K")
    assert body["input"]["fps"] == 60


def test_video_to_video_sends_the_picked_style() -> None:
    """The style rides the mode; the prompt is optional and a missing style is refused."""
    url = "https://v/s.mp4"
    body = eng.video_payload("video2video", prompt="", image_url=None, video_url=url, mode="anime")
    assert body == {"input": {"video": url, "style": "anime"}}
    with pytest.raises(ValueError, match="Pick a style"):
        eng.video_payload("video2video", prompt="p", image_url=None, video_url=url)


def test_video_styles_keep_code_label_and_cover(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pollo's style list is cut down to what the picker shows; entries without a code are skipped."""
    data: list[JsonValue] = [
        {"id": 1, "code": "anime", "label": "Anime", "img": "a.png", "coverWebp": "a.webp", "isVip": False},
        {"id": 2, "code": "", "label": "Broken"},
    ]

    def fake_get(url: str, **_kw: object) -> httpx2.Response:
        assert url.endswith("/config/video/video2video/styles")
        return httpx2.Response(200, json={"code": "SUCCESS", "data": data}, request=httpx2.Request("GET", url))

    monkeypatch.setattr(pollo_catalogue.httpx2, "get", fake_get)
    assert pollo.list_video_styles() == [{"code": "anime", "label": "Anime", "img": "a.webp"}]


def test_catalogue_marks_the_style_model(provider_keys: dict[str, str | None]) -> None:
    """Video to video picks a style, takes no first frame and carries the restyle tag's type."""
    provider_keys["pollo"] = "K"
    model = {m["id"]: m for m in pollo.list_models("video")}["pollo/video2video"]
    assert (model["styles"], model["type"], model["frame_images"]) == (True, "video2video", [])
