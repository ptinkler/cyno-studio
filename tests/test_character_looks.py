"""Tests for web.character_looks: a character's looks, the grid an image model gets, and making a new look."""

import base64
import importlib.util
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from PIL import Image

import web.characters as characters_mod
from tests.chat_fixtures import ConversationOut, png_bytes
from tests.jsonpath import dig, integer, must, seq, text
from web.character_sheet import forget, places, sheet
from web.chat import catalogue as chat_catalogue
from web.chat.helpers import conversation_dir
from web.core.metadata import MetadataDB
from web.providers import ImageRequest, openrouter
from web.types import JsonValue, ModelEntry

pytest_plugins = ["tests.chat_fixtures"]

MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "0050_character_looks.py"
REFS: ModelEntry = {
    "id": "i/refs",
    "name": "Refs",
    "input_modalities": ["text", "image"],
    "aspect_ratios": ["1:1", "3:4"],
}

ONE_REF: ModelEntry = {**REFS, "id": "i/one", "max_refs": 1}


def _picture(size: tuple[int, int], colour: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


def _character(client: TestClient, *colours: str, size: tuple[int, int] = (60, 80)) -> tuple[int, str]:
    """A character with a picture per colour in its first look: (its id, the look's)."""
    made = client.post("/api/characters", json={"name": "Mira"})
    for colour in colours:
        _add(client, integer(made, "id"), colour, size=size)
    return integer(made, "id"), text(made, "look_id")


def _add(
    client: TestClient, char_id: int, colour: str, look: str | None = None, size: tuple[int, int] = (60, 80)
) -> None:
    reply = client.post(
        f"/api/characters/{char_id}/images",
        params={"look": look} if look else {},
        files={"file": ("p.png", _picture(size, colour), "image/png")},
    )
    assert reply.status_code == 200


def _sheet(client: TestClient, char_id: int, look: str) -> Image.Image:
    reply = client.get(f"/api/characters/{char_id}/looks/{look}/sheet")
    assert reply.status_code == 200
    return Image.open(io.BytesIO(reply.content))


def _near(image: Image.Image, spot: tuple[int, int], colour: tuple[int, int, int]) -> bool:
    pixel = image.convert("RGB").getpixel(spot)
    assert isinstance(pixel, tuple)
    return all(abs(a - b) < 12 for a, b in zip(pixel, colour, strict=True))


class TestSheet:
    """The grid of a look's pictures."""

    def test_three_pictures_make_a_square_grid_with_an_empty_corner(self, client: TestClient) -> None:
        """Test the grid's shape, order and the corner left empty."""
        char_id, look = _character(client, "red", "blue", "lime")
        grid = _sheet(client, char_id, look)
        assert grid.size == (768 * 2, 1024 * 2)
        assert _near(grid, (300, 500), (255, 0, 0))
        assert _near(grid, (1100, 500), (0, 0, 255))
        assert _near(grid, (300, 1500), (0, 255, 0))
        assert _near(grid, (1100, 1500), (24, 24, 24))

    @pytest.mark.parametrize(("count", "cells"), [(2, (2, 1)), (4, (2, 2)), (5, (3, 2)), (6, (3, 2))])
    def test_the_grid_grows_with_the_pictures(self, client: TestClient, count: int, cells: tuple[int, int]) -> None:
        """Test the columns and rows for each number of pictures."""
        char_id, look = _character(client, *["red", "blue", "lime", "pink", "gold", "navy"][:count])
        assert _sheet(client, char_id, look).size == (768 * cells[0], 1024 * cells[1])

    def test_the_places_are_named_in_the_order_drawn(self) -> None:
        """Test the words the chat model gets for where each picture sits."""
        assert places(2) == ["left", "right"]
        assert places(3) == ["top left", "top right", "bottom left"]
        assert places(5) == ["top left", "top middle", "top right", "bottom left", "bottom middle"]

    def test_a_picture_of_another_shape_is_shown_whole(self, client: TestClient) -> None:
        """Test that nothing is cropped off a picture that isn't the main one's shape."""
        char_id, look = _character(client, "red")
        _add(client, char_id, "blue", size=(80, 20))
        grid = _sheet(client, char_id, look)
        assert _near(grid, (1152, 512), (0, 0, 255))
        assert _near(grid, (1152, 100), (24, 24, 24))

    def test_one_picture_is_itself_and_none_is_not_found(self, client: TestClient) -> None:
        """Test that a single picture is sent as it is."""
        char_id, look = _character(client, "red")
        assert _sheet(client, char_id, look).size == (60, 80)
        empty, blank = _character(client)
        assert client.get(f"/api/characters/{empty}/looks/{blank}/sheet").status_code == 404

    def test_it_is_redrawn_when_the_pictures_change_and_the_old_one_goes(self, client: TestClient) -> None:
        """Test that one kept grid follows the pictures."""
        char_id, look = _character(client, "red", "blue")
        _sheet(client, char_id, look)
        _add(client, char_id, "lime")
        assert _sheet(client, char_id, look).size == (768 * 2, 1024 * 2)
        assert len(list(characters_mod.char_dir(char_id).glob("sheet_*"))) == 1

    def test_asked_for_twice_at_once_it_is_drawn_once(self, client: TestClient) -> None:
        """The preview and the attachment come together: both get the grid, neither fails."""
        char_id, look = _character(client, "red", "blue")
        folder = characters_mod.char_dir(char_id)
        names = [p.name for p in sorted(folder.iterdir())]
        with ThreadPoolExecutor(8) as pool:
            for n in range(5):
                forget(folder, look)
                asked = [pool.submit(sheet, folder, look, names) for _ in range(8)]
                assert {must(a.result()).is_file() for a in asked} == {True}, n

    def test_it_attaches_to_a_chat_as_one_picture(self, client: TestClient, conv: ConversationOut) -> None:
        """Test that a look's reference imports its grid into a chat, the same file each time."""
        char_id, look = _character(client, "red", "blue", "lime")
        body = {"media_id": f"look:{char_id}/{look}", "target": "chat", "conversation_id": conv["id"]}
        first, again = client.post("/api/media/import", json=body), client.post("/api/media/import", json=body)
        assert text(first, "file") == text(again, "file")
        with Image.open(conversation_dir(conv["id"]) / text(first, "file")) as grid:
            assert grid.size == (768 * 2, 1024 * 2)
        for bad in (f"look:{char_id}/nope", "look:999/x", "look:x/y", f"look:{char_id}"):
            assert client.post("/api/media/import", json={**body, "media_id": bad}).status_code == 404


class TestLooks:
    """Adding, changing, choosing and deleting looks."""

    def test_each_look_keeps_its_own_pictures(self, client: TestClient) -> None:
        """Test that pictures go to the look asked for, and the chosen look's are the character's."""
        char_id, first = _character(client, "red")
        coat = text(client.post(f"/api/characters/{char_id}/looks", json={"name": "Coat"}), "looks", 1, "id")
        _add(client, char_id, "blue", coat)
        _add(client, char_id, "lime", coat)
        char = client.get(f"/api/characters/{char_id}")
        assert [len(seq(char, "looks", n, "images")) for n in (0, 1)] == [1, 2]
        assert (text(char, "look_id"), len(seq(char, "images"))) == (first, 1)
        chosen = client.patch(f"/api/characters/{char_id}", json={"look_id": coat})
        assert seq(chosen, "images") == seq(char, "looks", 1, "images")
        assert client.patch(f"/api/characters/{char_id}", json={"look_id": "nope"}).status_code == 404

    def test_a_look_is_renamed_reordered_and_deleted_with_its_files(self, client: TestClient) -> None:
        """Test that only the pictures dropped lose their files, and the chosen look falls back when deleted."""
        char_id, first = _character(client, "red")
        coat = text(client.post(f"/api/characters/{char_id}/looks", json={"name": "Coat"}), "looks", 1, "id")
        for colour in ("blue", "lime"):
            _add(client, char_id, colour, coat)
        blue, lime = seq(client.get(f"/api/characters/{char_id}"), "looks", 1, "images")
        url = f"/api/characters/{char_id}/looks/{coat}"
        changed = client.patch(url, json={"name": "Winter coat", "images": [lime, blue]})
        assert dig(changed, "looks", 1) == {"id": coat, "name": "Winter coat", "images": [lime, blue]}
        assert client.patch(url, json={"images": ["other.png"]}).status_code == 400
        client.patch(f"/api/characters/{char_id}", json={"look_id": coat})
        client.get(f"{url}/sheet")
        gone = client.delete(url)
        assert text(gone, "look_id") == first
        assert len(list(characters_mod.char_dir(char_id).iterdir())) == 1
        assert client.delete(f"/api/characters/{char_id}/looks/{first}").status_code == 400


class TestMake:
    """New look: made by an image model from the chosen look."""

    @pytest.fixture
    def sent(self, chat: None, monkeypatch: pytest.MonkeyPatch) -> list[tuple[ImageRequest, list[tuple[int, int]]]]:
        """Each request the stubbed image model got, with its reference pictures' sizes."""
        got: list[tuple[ImageRequest, list[tuple[int, int]]]] = []

        def generate_image(req: ImageRequest) -> tuple[list[tuple[bytes, str]], float | None]:
            sizes: list[tuple[int, int]] = []
            for path in req.ref_paths:
                with Image.open(path) as picture:
                    sizes.append(picture.size)
            got.append((req, sizes))
            return [(png_bytes(), "image/png")], 0.04

        monkeypatch.setattr(openrouter, "generate_image", generate_image)
        chat_catalogue.seed_models({"image": [REFS, ONE_REF], "video": [], "text": []})
        return got

    def test_it_sends_the_grid_and_the_change_and_chooses_the_result(
        self, client: TestClient, sent: list[tuple[ImageRequest, list[tuple[int, int]]]]
    ) -> None:
        """Test the request, that the look is saved and chosen, and that the clothing file doesn't stay."""
        char_id, _ = _character(client, "red", "blue", "lime")
        clothing = "data:image/png;base64," + base64.b64encode(_picture((30, 30), "navy")).decode()
        body = {"model": "i/refs", "name": "Coat", "change": "a long navy coat.", "clothing": clothing}
        made = client.post(f"/api/characters/{char_id}/looks/make", json=body)
        assert made.status_code == 200
        [(request, sizes)] = sent
        assert sizes == [(768 * 2, 1024 * 2), (30, 30)]
        assert request.aspect_ratio == "3:4"
        assert "Change: a long navy coat. The last image shows clothing" in request.prompt
        assert dig(made, "cost") == 0.04
        assert text(made, "character", "look_id") == text(made, "character", "looks", 1, "id")
        assert len(seq(made, "character", "images")) == 1
        assert not list(characters_mod.char_dir(char_id).glob("clothing_*"))

    def test_it_refuses_before_paying(
        self, client: TestClient, sent: list[tuple[ImageRequest, list[tuple[int, int]]]]
    ) -> None:
        """Test that nothing is sent without a picture, a model that takes the pictures, or a readable clothing one."""
        body = {"model": "i/refs", "name": "Coat", "change": "a coat"}
        empty, _ = _character(client)
        assert client.post(f"/api/characters/{empty}/looks/make", json=body).status_code == 400
        char_id, _ = _character(client, "red")
        url = f"/api/characters/{char_id}/looks/make"
        good = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
        assert client.post(url, json={**body, "model": "i/none"}).status_code == 400
        assert client.post(url, json={**body, "model": "i/one", "clothing": good}).status_code == 400
        for bad in ("data:text/plain;base64,aGk=", "data:image/png;base64,???", "nonsense"):
            assert client.post(url, json={**body, "clothing": bad}).status_code == 400
        assert sent == []


def _migrate(conn: sa.Connection, step: str) -> None:
    """Run one direction of migration 0050 on this connection."""
    spec = importlib.util.spec_from_file_location("migration_0050", MIGRATION)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(conn)):
        getattr(module, step)()


def _json(raw: object) -> list[JsonValue]:
    return cast("list[JsonValue]", json.loads(str(raw)))


def test_migration_makes_the_pictures_the_first_look(tmp_path: Path) -> None:
    """Test that 0050 keeps each character's pictures, in order, and can go back."""
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE characters (id INTEGER PRIMARY KEY, name VARCHAR(100), images_json TEXT)"))
        conn.execute(sa.text("INSERT INTO characters VALUES (1, 'Mira', '[\"b.png\", \"a.png\"]'), (2, 'Tom', NULL)"))
        _migrate(conn, "upgrade")
        rows = cast(
            "list[tuple[str, str]]",
            conn.execute(sa.text("SELECT look_id, looks_json FROM characters ORDER BY id")).all(),
        )
        assert [dig(_json(row[1]), 0, "images") for row in rows] == [["b.png", "a.png"], []]
        assert all(dig(_json(row[1]), 0, "id") == row[0] for row in rows)
        _migrate(conn, "downgrade")
        images = cast(
            "list[str]", conn.execute(sa.text("SELECT images_json FROM characters ORDER BY id")).scalars().all()
        )
        assert [_json(row) for row in images] == [["b.png", "a.png"], []]


def test_a_branch_copies_every_look(client: TestClient, conv: ConversationOut, db: MetadataDB) -> None:
    """Test that copying a chat's character into another chat keeps its looks and the chosen one."""
    char_id, _ = _character(client, "red")
    coat = text(client.post(f"/api/characters/{char_id}/looks", json={"name": "Coat"}), "looks", 1, "id")
    _add(client, char_id, "blue", coat)
    client.patch(f"/api/characters/{char_id}", json={"look_id": coat})
    copy = characters_mod.copy_to_conversation(must(db.get_character(char_id)), conv["id"], db)
    assert [k["name"] for k in copy.looks] == ["Look 1", "Coat"]
    assert copy.look["name"] == "Coat"
    assert len(list(characters_mod.char_dir(copy.id).glob("img_*"))) == 2
