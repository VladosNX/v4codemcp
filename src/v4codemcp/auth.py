from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def read_or_create_token(path: Path) -> tuple[str, bool]:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or not path.parent.is_dir():
        raise ValueError(f"Configuration directory must be a real directory: {path.parent}")
    path.parent.chmod(0o700)
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Token path must be a regular file: {path}")
        token = path.read_text(encoding="utf-8").strip()
        if not token:
            raise ValueError(f"Token file is empty: {path}")
        if len(token) < 43:
            raise ValueError(f"Token file does not contain a 256-bit token: {path}")
        path.chmod(0o600)
        return token, False
    token = generate_token()
    fd = path.open("x", encoding="utf-8")
    try:
        fd.write(token + "\n")
    finally:
        fd.close()
    path.chmod(0o600)
    return token, True


def rotate_token(path: Path) -> str:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or not path.parent.is_dir():
        raise ValueError(f"Configuration directory must be a real directory: {path.parent}")
    path.parent.chmod(0o700)
    token = generate_token()
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(token + "\n")
    tmp.replace(path)
    path.chmod(0o600)
    return token


def token_matches(expected: str, supplied: str | None) -> bool:
    return supplied is not None and hmac.compare_digest(expected, supplied)


def token_is_configured(path: Path) -> bool:
    if not path.exists():
        return False
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Token path must be a regular file: {path}")
    token = path.read_text(encoding="utf-8").strip()
    if token and len(token) < 43:
        raise ValueError(f"Token file does not contain a 256-bit token: {path}")
    return bool(token)
