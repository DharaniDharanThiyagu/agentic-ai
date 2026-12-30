import shutil
import uuid
from pathlib import Path

from app.core.config import get_settings


def get_storage_root() -> Path:
    settings = get_settings()
    root = Path(settings.file_storage_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_upload(raw_bytes: bytes, extension: str) -> tuple[str, str]:
    root = get_storage_root()
    stored_filename = f"{uuid.uuid4().hex}{extension.lower()}"
    storage_path = root / stored_filename
    with storage_path.open("xb") as target:
        target.write(raw_bytes)
    return stored_filename, str(storage_path)


def resolve_stored_file(storage_path: str) -> Path:
    root = get_storage_root()
    resolved = Path(storage_path).resolve()
    if root not in resolved.parents:
        raise ValueError("Invalid storage path")
    if not resolved.is_file():
        raise FileNotFoundError("Stored file not found")
    return resolved


def delete_stored_file(storage_path: str) -> None:
    try:
        resolved = resolve_stored_file(storage_path)
        resolved.unlink(missing_ok=True)
    except (ValueError, FileNotFoundError):
        return
