"""Photo decode, normalisation and on-disk layout (BUILD_SPEC §6.1).

Pure functions over bytes and paths: nothing here touches the database or the
request. The client already resizes with a canvas before upload, which is what
converts HEIC on an iPhone and turns a 4MB cellular upload into ~250KB -- but a
Shortcut, a desktop drag-and-drop or a curl can still deliver the original, so
the server re-decodes every upload rather than trusting what arrived.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import pillow_heif
from PIL import Image, ImageOps, UnidentifiedImageError

pillow_heif.register_heif_opener()

#: Long edge, pixels. The spec's figure; enough for a phone screen at 3x.
MAX_EDGE = 1600
QUALITY = 82

#: Rejected before Pillow sees it. The client sends ~250KB after its resize, so
#: anything past this is an original -- still fine, but it bounds the decode.
MAX_UPLOAD_BYTES = 24 * 1024 * 1024

ANGLES = ("front", "side", "back")


class ImageRejected(ValueError):
    """Not an image, or one we will not decode."""


@dataclass(frozen=True)
class ProcessedImage:
    data: bytes
    width: int
    height: int


def process(raw: bytes) -> ProcessedImage:
    """Decode, orient, downscale, re-encode as JPEG with no EXIF.

    The order matters and is the one thing to preserve if this is ever touched:
    `exif_transpose` reads the orientation tag and bakes the rotation into the
    pixels, so it has to run *before* the save that discards EXIF. Reverse them
    and every portrait photo comes out sideways, permanently.

    EXIF is stripped deliberately (§6.1). iPhone photos carry GPS coordinates,
    and these are progress photos taken at home -- the home address has no
    business being embedded in them.
    """
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageRejected("that image is too large")

    try:
        img = Image.open(BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageRejected("that file is not an image we can read") from exc

    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
    # RGB rather than the source mode: a PNG with alpha cannot be saved as JPEG,
    # and a P-mode GIF would quantise badly.
    img = img.convert("RGB")

    buffer = BytesIO()
    # No `exif=` argument -- that is what strips it. Passing img.info["exif"]
    # here would silently restore the GPS tags.
    img.save(buffer, "JPEG", quality=QUALITY, optimize=True)
    return ProcessedImage(data=buffer.getvalue(), width=img.width, height=img.height)


def relative_path(user_id: int, entry_id: int, angle: str) -> str:
    """`<user_id>/<entry_id>/<angle>.jpg`, as recorded in `photos.file_path`.

    Stored relative so that moving PHOTO_ROOT -- a bind mount that has already
    changed shape once -- does not invalidate every row.
    """
    return f"{user_id}/{entry_id}/{angle}.jpg"


def write(root: Path, rel_path: str, data: bytes) -> None:
    dest = root / rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def unlink(root: Path, rel_path: str) -> None:
    """Remove the file and any directory it leaves empty.

    Tolerates a missing file (§6.2): a half-finished delete, or a restore of the
    database without the photos, must not make the entry undeletable.
    """
    dest = root / rel_path
    dest.unlink(missing_ok=True)
    try:
        dest.parent.rmdir()
    except OSError:
        # Still holds other angles, or never existed. Either way, nothing to do.
        pass
