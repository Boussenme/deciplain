"""Byte-exact file proposals, with a bounded, JSON-safe image format for durable handoffs."""
from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Mapping, TypedDict


class BinaryImage(TypedDict):
    encoding: str
    data: str
    sha256: str
    size: int


FileContent = str | BinaryImage
IMAGE_LANGUAGE = "deciplain-image-v1"
MAX_IMAGE_BYTES = 12_000_000
MAX_PROPOSAL_IMAGE_BYTES = 48_000_000
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def image_path(rel: str) -> bool:
    return Path(rel).suffix.lower() in _IMAGE_SUFFIXES


def _validate_image(rel: str, data: bytes) -> None:
    """Check format/extension agreement, without executing a decoder on untrusted bytes."""
    if not 0 < len(data) <= MAX_IMAGE_BYTES:
        raise ValueError(f"IMAGE_SIZE_LIMIT:{rel} (max {MAX_IMAGE_BYTES} bytes)")
    suffix = Path(rel).suffix.lower()
    if suffix == ".png":
        valid = (data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                 and data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82") and len(data) >= 45)
    elif suffix in (".jpg", ".jpeg"):
        valid = len(data) >= 4 and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
    elif suffix == ".webp":
        valid = (len(data) >= 20 and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
                 and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
                 and int.from_bytes(data[4:8], "little") == len(data) - 8)
    elif suffix == ".gif":
        valid = len(data) >= 14 and data[:6] in (b"GIF87a", b"GIF89a") and data.endswith(b";")
    else:
        raise ValueError(f"UNSUPPORTED_BINARY_FILE:{rel}")
    if not valid:
        raise ValueError(f"INVALID_IMAGE_FORMAT:{rel}")


def image_content(rel: str, data: bytes) -> BinaryImage:
    _validate_image(rel, data)
    return {"encoding": "base64", "data": base64.b64encode(data).decode("ascii"),
            "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def file_bytes(rel: str, content: FileContent) -> bytes:
    """Decode and verify a proposal. Legacy string contents remain ordinary UTF-8 text."""
    if isinstance(content, str):
        if image_path(rel):
            raise ValueError(f"IMAGE_REQUIRES_BINARY_CONTENT:{rel}")
        if "\x00" in content:
            raise ValueError(f"UNSUPPORTED_BINARY_FILE:{rel}")
        return content.encode("utf-8")
    if (not isinstance(content, dict) or set(content) != {"encoding", "data", "sha256", "size"}
            or content.get("encoding") != "base64" or not isinstance(content.get("data"), str)
            or not isinstance(content.get("sha256"), str) or type(content.get("size")) is not int):
        raise ValueError(f"INVALID_BINARY_CONTENT:{rel}")
    size = content["size"]
    encoded = content["data"]
    if not 0 < size <= MAX_IMAGE_BYTES or len(encoded) != 4 * ((size + 2) // 3):
        raise ValueError(f"IMAGE_SIZE_LIMIT:{rel}")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"INVALID_BINARY_ENCODING:{rel}") from exc
    if len(data) != size or hashlib.sha256(data).hexdigest() != content["sha256"]:
        raise ValueError(f"BINARY_INTEGRITY_ERROR:{rel}")
    _validate_image(rel, data)
    return data


def file_sha256(rel: str, content: FileContent) -> str:
    return hashlib.sha256(file_bytes(rel, content)).hexdigest()


def validate_image_budget(files: Mapping[str, FileContent]) -> None:
    total = 0
    for rel, content in files.items():
        if not isinstance(content, str):
            total += len(file_bytes(rel, content))
            if total > MAX_PROPOSAL_IMAGE_BYTES:
                raise ValueError(f"PROPOSAL_IMAGE_SIZE_LIMIT:{MAX_PROPOSAL_IMAGE_BYTES} bytes")


def binary_summary(content: BinaryImage) -> str:
    return f"[Binary image: {content['size']} bytes, SHA-256 {content['sha256']}. Image pixels must be checked visually.]"


def regular_file_path(workspace_dir: Path, rel: str) -> Path:
    """A proposed write target must be contained and must never follow a symbolic link."""
    if (not rel or rel != rel.strip() or "\\" in rel or "\x00" in rel or PurePosixPath(rel).is_absolute()
            or PureWindowsPath(rel).drive or any(part in ("", ".", "..") or ":" in part for part in rel.split("/"))):
        raise PermissionError(f"UNSAFE_PROPOSAL_PATH:{rel}")
    dest = workspace_dir.resolve()
    for part in rel.split("/"):
        dest /= part
        if dest.is_symlink() or getattr(dest, "is_junction", lambda: False)():
            raise PermissionError(f"SYMLINK_PROPOSAL_PATH:{rel}")
    if dest.exists() and not dest.is_file():
        raise PermissionError(f"NON_REGULAR_PROPOSAL_PATH:{rel}")
    return dest
