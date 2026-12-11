from __future__ import annotations

import os
from pathlib import Path


class PathAccessError(ValueError):
    """Raised when a path escapes the configured CWD boundary."""


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _is_sensitive(path: Path) -> bool:
    home = Path.home().resolve()
    denied = [home / ".ssh", home / ".gnupg", home / ".config"]
    for item in denied:
        if _is_within(path, item.resolve(strict=False)):
            return True
    return path == Path("/") or path in {Path("/etc"), Path("/proc"), Path("/sys"), Path("/dev"), Path("/boot")}


def resolve_cwd_path(value: str | Path, root: Path, *, for_write: bool = False) -> Path:
    root = root.resolve(strict=True)
    raw = Path(value).expanduser()
    candidate = raw if raw.is_absolute() else root / raw
    # Resolve existing symlink components, including parent directories for a new file.
    if for_write and candidate.is_symlink():
        resolved = candidate.resolve(strict=False)
    elif for_write and not candidate.exists():
        missing: list[str] = []
        ancestor = candidate
        while not ancestor.exists() and ancestor != ancestor.parent:
            missing.append(ancestor.name)
            ancestor = ancestor.parent
        resolved = ancestor.resolve(strict=True)
        for component in reversed(missing):
            resolved /= component
    else:
        resolved = candidate.resolve(strict=True)
    if not _is_within(resolved, root):
        raise PathAccessError("Path is outside the server CWD")
    if _is_sensitive(resolved):
        raise PathAccessError("Access to sensitive or system paths is denied")
    if for_write and resolved.exists() and not resolved.is_file():
        raise PathAccessError("Write target must be a file")
    return resolved


def validate_working_directory(value: str | Path | None, root: Path) -> Path:
    if value is None or value == "":
        return root.resolve(strict=True)
    path = resolve_cwd_path(value, root)
    if not path.is_dir():
        raise PathAccessError("Working directory must be a directory")
    return path


def validate_url_host(url_host: str) -> bool:
    return url_host.lower() in {"localhost", "127.0.0.1", "::1", "[::1]"}
