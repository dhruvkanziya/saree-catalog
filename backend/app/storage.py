"""Saves and loads image files: on this computer, or in a Cloud Storage bucket."""
import io
import uuid

from PIL import Image as PILImage
from PIL import ImageOps, UnidentifiedImageError

from .config import DATA_DIR, GCS_BUCKET

IMAGE_DIR = DATA_DIR / "images"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)


class BadImage(Exception):
    pass


def clean_photo(data: bytes) -> bytes:
    """Check it is a real photo, fix phone rotation, shrink it, return JPEG bytes."""
    try:
        photo = PILImage.open(io.BytesIO(data))
        if photo.format not in {"JPEG", "PNG", "WEBP"}:
            raise BadImage("Please upload JPG, PNG or WEBP photos.")
        photo = ImageOps.exif_transpose(photo).convert("RGB")
    except (UnidentifiedImageError, OSError, PILImage.DecompressionBombError) as exc:
        raise BadImage("This file is not a readable photo.") from exc
    photo.thumbnail((1600, 1600))
    out = io.BytesIO()
    photo.save(out, "JPEG", quality=90)
    return out.getvalue()


def _blob(filename: str):
    global _bucket
    if _bucket is None:
        from google.cloud import storage
        _bucket = storage.Client().bucket(GCS_BUCKET)
    return _bucket.blob(f"images/{filename}")


_bucket = None


def save(data: bytes) -> str:
    filename = f"{uuid.uuid4().hex}.jpg"
    if GCS_BUCKET:
        _blob(filename).upload_from_string(data, content_type="image/jpeg")
    else:
        (IMAGE_DIR / filename).write_bytes(data)
    return filename


def load(filename: str) -> bytes:
    if GCS_BUCKET:
        return _blob(filename).download_as_bytes()
    return (IMAGE_DIR / filename).read_bytes()


def delete(filename: str) -> None:
    if GCS_BUCKET:
        _blob(filename).delete()
    else:
        (IMAGE_DIR / filename).unlink(missing_ok=True)
