"""Checks and stores uploaded files.

Files go to STORAGE_DIR under random names. To move to cloud storage later,
only store(), open_file() and discard() here need to change.
"""
import hashlib
import os
import re
import tempfile
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from flask import current_app

from app.common.errors import NotFound, ValidationError

OFFICE = "application/vnd.openxmlformats-officedocument."
TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "docx": OFFICE + "wordprocessingml.document",
    "xlsx": OFFICE + "spreadsheetml.sheet",
    "csv": "text/csv",
    "txt": "text/plain",
}


@dataclass(frozen=True)
class StoredFile:
    key: str
    name: str
    content_type: str
    size: int
    sha256: str


def store(upload, folder: str) -> StoredFile:
    """Save a werkzeug upload. The type is decided by the content, not the client."""
    name = clean_name(upload.filename)
    extension = name.rpartition(".")[2].lower()
    if extension not in TYPES:
        raise _refused("Allowed files: " + ", ".join(sorted(TYPES)) + ".")

    key = f"{folder}/{uuid.uuid4().hex}"
    target = _path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent)
    try:
        digest, size = hashlib.sha256(), 0
        with os.fdopen(handle, "wb") as output:
            while chunk := upload.stream.read(64 * 1024):
                output.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        if not size:
            raise _refused("The file is empty.")
        if not _content_matches(Path(temporary), extension):
            raise _refused(f"The content is not a valid .{extension} file.")
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return StoredFile(key, name, TYPES[extension], size, digest.hexdigest())


def open_file(key: str):
    try:
        return _path(key).open("rb")
    except FileNotFoundError:
        raise NotFound("The file is missing from storage.") from None


def discard(key: str) -> None:
    """Only for a file whose database row was never saved."""
    _path(key).unlink(missing_ok=True)


def clean_name(name: str | None) -> str:
    name = unicodedata.normalize("NFC", (name or "").replace("\\", "/").rpartition("/")[2])
    # Control and direction characters can make a name look like another type.
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = re.sub(r'[<>:"|?*]', "_", name).strip(" .")
    stem, dot, extension = name.rpartition(".")
    if not stem or not dot:
        raise _refused("The file needs a name with an ending such as .pdf.")
    return f"{stem[:180]}.{extension[:10]}"


def _path(key: str) -> Path:
    return Path(current_app.config["STORAGE_DIR"]) / key


def _refused(message: str) -> ValidationError:
    return ValidationError(fields={"file": [message]})


def _content_matches(path: Path, extension: str) -> bool:
    with path.open("rb") as file:
        start = file.read(8)
    if extension == "pdf":
        return start.startswith(b"%PDF-")
    if extension == "png":
        return start == b"\x89PNG\r\n\x1a\n"
    if extension in ("jpg", "jpeg"):
        return start.startswith(b"\xff\xd8\xff")
    if extension in ("docx", "xlsx"):
        try:
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, ValueError, NotImplementedError):
            return False
        main = "word/document.xml" if extension == "docx" else "xl/workbook.xml"
        macros = any(name.lower().endswith("vbaproject.bin") for name in names)
        return "[Content_Types].xml" in names and main in names and not macros
    return _is_text(path)


def _is_text(path: Path) -> bool:
    try:
        with path.open(encoding="utf-8") as file:
            while chunk := file.read(64 * 1024):
                if "\x00" in chunk:
                    return False
    except UnicodeDecodeError:
        return False
    return True
