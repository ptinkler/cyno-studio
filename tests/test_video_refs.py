"""web.chat.video_refs: how many pictures a video model takes, and what the chat model is told of them."""

import pytest

from web.chat import video_refs
from web.chat.catalogue import ModelInfo

FRAMES: ModelInfo = {"frame_images": ["first_frame", "last_frame"]}
BOTH: ModelInfo = {**FRAMES, "ref_mode": {"types": ["image", "video"], "max": 9, "limits": {"image": 5}}}
CLIPS: ModelInfo = {**FRAMES, "ref_mode": {"types": ["video"], "max": 2}}


@pytest.mark.parametrize(("info", "alone", "with_character"), [(FRAMES, 2, 2), (BOTH, 2, 5), (CLIPS, 2, 2), ({}, 0, 0)])
def test_a_character_makes_room_for_references(info: ModelInfo, alone: int, with_character: int) -> None:
    """Frames are at most two; references have the model's own limit."""
    assert video_refs.max_pictures(info, with_character=False) == alone
    assert video_refs.max_pictures(info, with_character=True) == with_character


def test_the_help_says_when_pictures_are_references() -> None:
    """Only for a model that takes pictures both ways."""
    assert "references instead" in video_refs.pictures_help(BOTH)
    assert video_refs.pictures_help(CLIPS) == video_refs.pictures_help(FRAMES)
    assert "references" not in video_refs.pictures_help(FRAMES)


def test_a_grid_goes_only_where_it_is_not_a_frame() -> None:
    """A video must not open on a grid."""
    assert video_refs.takes_grids(BOTH)
    assert not video_refs.takes_grids(FRAMES)
    assert not video_refs.takes_grids(CLIPS)
    assert not video_refs.takes_grids(None)
