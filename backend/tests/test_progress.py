"""BUILD_SPEC §6, §7 / §11 Phase 8 acceptance -- progress entries and photos.

The three gates the phase names: an iPhone HEIC stores as a correctly-oriented
JPEG, the stored file carries no GPS, and one user asking for the other's
photo id gets 404.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import _apply_pragmas, get_session
from app.main import create_app
from app.models import Base
from app.services import photostore

USER_A = "stibbz"
USER_B = "partner"


@pytest.fixture
def db_file(tmp_path):
    path = tmp_path / "progress.db"
    sync = create_engine(f"sqlite:///{path}", future=True)
    event.listen(sync, "connect", _apply_pragmas)
    Base.metadata.create_all(sync)
    yield path, sync
    sync.dispose()


@pytest.fixture
def sync_session(db_file):
    _, sync = db_file
    with Session(sync) as s:
        yield s


@pytest.fixture
def photo_root(tmp_path):
    return tmp_path / "photos"


@pytest.fixture
def client(db_file, photo_root, tmp_path, monkeypatch):
    path, _ = db_file
    monkeypatch.setenv("TRUST_AUTH_HEADERS", "true")
    monkeypatch.setenv("PHOTO_ROOT", str(photo_root))
    monkeypatch.setenv("STATIC_ROOT", str(tmp_path / "static"))
    get_settings.cache_clear()

    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", future=True)
    event.listen(engine.sync_engine, "connect", _apply_pragmas)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with maker() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = override
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def as_user(username: str) -> dict[str, str]:
    return {"X-authentik-username": username}


def make_jpeg(
    size: tuple[int, int] = (60, 30),
    *,
    orientation: int | None = None,
    gps: bool = False,
) -> bytes:
    """A recognisable image: left half red, right half blue, so a rotation is
    visible in the pixels rather than only in the dimensions."""
    img = Image.new("RGB", size, "red")
    draw = ImageDraw.Draw(img)
    draw.rectangle([size[0] // 2, 0, size[0], size[1]], fill="blue")

    exif = img.getexif()
    if orientation is not None:
        exif[274] = orientation
    if gps:
        # 0x8825 is the GPS IFD -- the one the strip exists for.
        gps_ifd = exif.get_ifd(0x8825)
        gps_ifd[1] = "N"
        gps_ifd[2] = (52.0, 5.0, 0.0)
        gps_ifd[3] = "E"
        gps_ifd[4] = (4.0, 54.0, 0.0)

    buffer = BytesIO()
    img.save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def upload(client: TestClient, entry_id: int, angle: str, data: bytes, user=USER_A):
    return client.post(
        f"/api/progress/{entry_id}/photos",
        files={"file": ("photo.jpg", data, "image/jpeg")},
        data={"angle": angle},
        headers=as_user(user),
    )


def new_entry(client: TestClient, day: str, user=USER_A, **fields) -> dict:
    res = client.post(
        "/api/progress", json={"date": day, **fields}, headers=as_user(user)
    )
    assert res.status_code == 201, res.text
    return res.json()


# --------------------------------------------------------------------------
# entries
# --------------------------------------------------------------------------


def test_entry_round_trip(client):
    entry = new_entry(
        client,
        "2026-09-14",
        weight_kg=94.0,
        waist_cm=104.5,
        notes="week 0",
    )
    assert entry["weight_kg"] == 94.0
    assert entry["photos"] == []

    listed = client.get("/api/progress", headers=as_user(USER_A)).json()
    assert [e["date"] for e in listed] == ["2026-09-14"]


def test_second_post_on_the_same_date_updates_rather_than_409s(client):
    """The add form is the editor -- a second photo the same evening is the same
    entry, not a collision."""
    first = new_entry(client, "2026-09-14", weight_kg=94.0)
    second = new_entry(client, "2026-09-14", waist_cm=104.0)

    assert second["id"] == first["id"]
    assert second["waist_cm"] == 104.0
    # Untouched by a request that did not mention it.
    assert second["weight_kg"] == 94.0


def test_patch_clears_a_field_with_an_explicit_null(client):
    entry = new_entry(client, "2026-09-14", waist_cm=104.0)
    res = client.patch(
        f"/api/progress/{entry['id']}",
        json={"waist_cm": None},
        headers=as_user(USER_A),
    )
    assert res.status_code == 200
    assert res.json()["waist_cm"] is None


def test_patch_onto_an_occupied_date_conflicts(client):
    new_entry(client, "2026-09-14")
    second = new_entry(client, "2026-09-21")
    res = client.patch(
        f"/api/progress/{second['id']}",
        json={"date": "2026-09-14"},
        headers=as_user(USER_A),
    )
    assert res.status_code == 409


def test_entries_are_filed_under_the_active_goal(client):
    goal = client.post(
        "/api/goals",
        json={
            "start_date": "2026-09-14",
            "start_weight_kg": 94.0,
            "target_date": "2027-07-05",
            "target_weight_kg": 80.5,
        },
        headers=as_user(USER_A),
    ).json()
    entry = new_entry(client, "2026-09-14")
    assert entry["goal_id"] == goal["id"]


# --------------------------------------------------------------------------
# the image pipeline
# --------------------------------------------------------------------------


def test_orientation_is_baked_in_before_exif_is_stripped(client, photo_root):
    """Phase 8 gate: a HEIC from a real iPhone stores a correctly-oriented JPEG.

    Orientation 6 means "rotate 90 CW to display", so a 60x30 landscape source
    must come back 30x60 -- and the half that was red on the left has to end up
    on top. Getting the order wrong leaves every portrait photo sideways.
    """
    entry = new_entry(client, "2026-09-14")
    res = upload(client, entry["id"], "front", make_jpeg((60, 30), orientation=6))
    assert res.status_code == 201, res.text
    assert (res.json()["width"], res.json()["height"]) == (30, 60)

    stored = Image.open(photo_root / f"1/{entry['id']}/front.jpg")
    assert stored.size == (30, 60)
    top = stored.getpixel((15, 5))
    bottom = stored.getpixel((15, 55))
    assert top[0] > top[2], "the red half should be on top after the rotation"
    assert bottom[2] > bottom[0], "the blue half should be at the bottom"


def test_heic_is_decoded(client, photo_root):
    """The client resizes with a canvas first, which converts on iOS -- but a
    Shortcut or a desktop upload still delivers the original."""
    source = Image.new("RGB", (80, 40), "red")
    buffer = BytesIO()
    try:
        source.save(buffer, "HEIF")
    except (OSError, ValueError) as exc:  # pragma: no cover - encoder-dependent
        pytest.skip(f"no HEIF encoder in this build: {exc}")

    entry = new_entry(client, "2026-09-14")
    res = client.post(
        f"/api/progress/{entry['id']}/photos",
        files={"file": ("IMG_0001.HEIC", buffer.getvalue(), "image/heic")},
        data={"angle": "front"},
        headers=as_user(USER_A),
    )
    assert res.status_code == 201, res.text

    stored = Image.open(photo_root / f"1/{entry['id']}/front.jpg")
    assert stored.format == "JPEG"
    assert stored.size == (80, 40)


def test_stored_file_carries_no_gps(client, photo_root):
    """Phase 8 gate. These are photos taken at home; the home address has no
    business travelling with them."""
    entry = new_entry(client, "2026-09-14")
    upload(client, entry["id"], "front", make_jpeg(gps=True))

    path = photo_root / f"1/{entry['id']}/front.jpg"
    stored = Image.open(path)
    assert dict(stored.getexif()) == {}
    assert stored.getexif().get_ifd(0x8825) == {}
    # Belt and braces: no APP1/Exif segment at all in the bytes on disk.
    assert b"Exif\x00\x00" not in path.read_bytes()


def test_oversize_image_is_downscaled_to_the_long_edge(client):
    entry = new_entry(client, "2026-09-14")
    res = upload(client, entry["id"], "front", make_jpeg((3000, 2000)))
    assert (res.json()["width"], res.json()["height"]) == (photostore.MAX_EDGE, 1067)


def test_a_non_image_is_rejected(client):
    entry = new_entry(client, "2026-09-14")
    res = upload(client, entry["id"], "front", b"not an image at all")
    assert res.status_code == 422


def test_unknown_angle_is_rejected(client):
    entry = new_entry(client, "2026-09-14")
    res = upload(client, entry["id"], "sideways", make_jpeg())
    assert res.status_code == 422


def test_re_uploading_an_angle_replaces_it(client, photo_root):
    """One photo per angle, or "the front photo from week 4" names two images and
    the compare view has to guess."""
    entry = new_entry(client, "2026-09-14")
    first = upload(client, entry["id"], "front", make_jpeg((60, 30))).json()
    second = upload(client, entry["id"], "front", make_jpeg((40, 20))).json()

    assert second["id"] == first["id"]
    assert second["width"] == 40

    listed = client.get("/api/progress", headers=as_user(USER_A)).json()
    assert len(listed[0]["photos"]) == 1
    assert Image.open(photo_root / f"1/{entry['id']}/front.jpg").size == (40, 20)


# --------------------------------------------------------------------------
# serving and ownership
# --------------------------------------------------------------------------


def test_photo_bytes_are_served_to_their_owner(client):
    entry = new_entry(client, "2026-09-14")
    photo = upload(client, entry["id"], "front", make_jpeg()).json()

    res = client.get(f"/api/photos/{photo['id']}", headers=as_user(USER_A))
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/jpeg"
    assert res.headers["cache-control"] == "private, max-age=86400"
    assert Image.open(BytesIO(res.content)).format == "JPEG"


def test_one_user_cannot_read_the_others_photo(client):
    """Phase 8 gate, and the one that matters. 404 rather than 403: a 403 would
    confirm the id exists."""
    entry = new_entry(client, "2026-09-14")
    photo = upload(client, entry["id"], "front", make_jpeg()).json()

    # User B exists and has an entry of their own, so this is not a
    # does-the-user-exist accident.
    new_entry(client, "2026-09-14", user=USER_B)

    assert client.get(f"/api/photos/{photo['id']}", headers=as_user(USER_B)).status_code == 404
    assert client.get("/api/progress", headers=as_user(USER_B)).json()[0]["photos"] == []


def test_one_user_cannot_touch_the_others_entry(client):
    entry = new_entry(client, "2026-09-14")

    assert client.patch(
        f"/api/progress/{entry['id']}", json={"weight_kg": 70.0}, headers=as_user(USER_B)
    ).status_code == 404
    assert client.delete(
        f"/api/progress/{entry['id']}", headers=as_user(USER_B)
    ).status_code == 404
    assert upload(client, entry["id"], "front", make_jpeg(), user=USER_B).status_code == 404


def test_one_user_cannot_delete_the_others_photo(client, photo_root):
    entry = new_entry(client, "2026-09-14")
    photo = upload(client, entry["id"], "front", make_jpeg()).json()

    assert client.delete(
        f"/api/photos/{photo['id']}", headers=as_user(USER_B)
    ).status_code == 404
    assert (photo_root / f"1/{entry['id']}/front.jpg").is_file()


# --------------------------------------------------------------------------
# deletion unlinks
# --------------------------------------------------------------------------


def test_deleting_a_photo_removes_the_file(client, photo_root):
    entry = new_entry(client, "2026-09-14")
    photo = upload(client, entry["id"], "front", make_jpeg()).json()
    path = photo_root / f"1/{entry['id']}/front.jpg"
    assert path.is_file()

    assert client.delete(
        f"/api/photos/{photo['id']}", headers=as_user(USER_A)
    ).status_code == 204
    assert not path.exists()


def test_deleting_an_entry_removes_its_files(client, photo_root):
    """The rows cascade; the files do not. Without the unlink the disk keeps
    every photo the app has forgotten about."""
    entry = new_entry(client, "2026-09-14")
    upload(client, entry["id"], "front", make_jpeg())
    upload(client, entry["id"], "side", make_jpeg())
    entry_dir = photo_root / f"1/{entry['id']}"
    assert len(list(entry_dir.iterdir())) == 2

    assert client.delete(
        f"/api/progress/{entry['id']}", headers=as_user(USER_A)
    ).status_code == 204
    assert not entry_dir.exists()
    assert client.get("/api/progress", headers=as_user(USER_A)).json() == []


def test_deleting_an_entry_tolerates_a_missing_file(client, photo_root):
    """A restore of the database without the photos must not make an entry
    undeletable."""
    entry = new_entry(client, "2026-09-14")
    upload(client, entry["id"], "front", make_jpeg())
    (photo_root / f"1/{entry['id']}/front.jpg").unlink()

    assert client.delete(
        f"/api/progress/{entry['id']}", headers=as_user(USER_A)
    ).status_code == 204


def test_a_photo_row_without_its_file_is_404_not_500(client, photo_root):
    entry = new_entry(client, "2026-09-14")
    photo = upload(client, entry["id"], "front", make_jpeg()).json()
    (photo_root / f"1/{entry['id']}/front.jpg").unlink()

    assert client.get(
        f"/api/photos/{photo['id']}", headers=as_user(USER_A)
    ).status_code == 404


def test_deleting_a_goal_keeps_its_entries(client):
    """A goal is a plan; an entry is a measurement of a body on a date, and it
    does not stop being true because the plan is gone."""
    goal = client.post(
        "/api/goals",
        json={
            "start_date": "2026-09-14",
            "start_weight_kg": 94.0,
            "target_date": "2027-07-05",
            "target_weight_kg": 80.5,
        },
        headers=as_user(USER_A),
    ).json()
    entry = new_entry(client, "2026-09-14", weight_kg=94.0)
    assert entry["goal_id"] == goal["id"]

    client.delete(f"/api/goals/{goal['id']}", headers=as_user(USER_A))

    listed = client.get("/api/progress", headers=as_user(USER_A)).json()
    assert len(listed) == 1
    assert listed[0]["goal_id"] is None


def test_dates_come_back_newest_first(client):
    for day in ("2026-09-14", "2026-10-12", "2026-09-28"):
        new_entry(client, day)
    listed = client.get("/api/progress", headers=as_user(USER_A)).json()
    assert [e["date"] for e in listed] == ["2026-10-12", "2026-09-28", "2026-09-14"]
    assert date.fromisoformat(listed[0]["date"]) > date.fromisoformat(listed[-1]["date"])
