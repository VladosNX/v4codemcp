from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Any

from ..security import resolve_cwd_path


def list_files(root: Path, path: str = ".", max_depth: int = 2, exclude: list[str] | None = None) -> list[dict[str, Any]]:
    if max_depth < 0 or max_depth > 20:
        raise ValueError("max_depth must be between 0 and 20")
    base = resolve_cwd_path(path, root)
    if not base.is_dir():
        raise ValueError("path must be a directory")
    excludes = exclude or []
    results: list[dict[str, Any]] = []

    def walk(directory: Path, depth: int) -> None:
        for item in sorted(directory.iterdir(), key=lambda p: p.name.casefold()):
            rel = item.relative_to(root).as_posix()
            if any(fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(item.name, pattern) for pattern in excludes):
                continue
            try:
                safe = resolve_cwd_path(item, root)
            except (OSError, ValueError):
                continue
            is_dir = safe.is_dir()
            results.append({"path": rel, "type": "directory" if is_dir else "file"})
            if is_dir and depth < max_depth and not item.is_symlink():
                walk(safe, depth + 1)

    walk(base, 0)
    return results


def read_file(root: Path, path: str, start_line: int | None = None, end_line: int | None = None, max_bytes: int = 1_000_000) -> dict[str, Any]:
    target = resolve_cwd_path(path, root)
    if not target.is_file():
        raise ValueError("path must be a file")
    if target.stat().st_size > max_bytes:
        raise ValueError(f"File is larger than the read limit ({max_bytes} bytes)")
    data = target.read_bytes()
    if b"\x00" in data:
        return {"path": target.relative_to(root).as_posix(), "binary": True, "size": len(data)}
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if start_line is not None or end_line is not None:
        start = 1 if start_line is None else start_line
        end = len(lines) if end_line is None else end_line
        if start < 1 or end < start:
            raise ValueError("line range must satisfy 1 <= start_line <= end_line")
        text = "\n".join(lines[start - 1:end])
    return {"path": target.relative_to(root).as_posix(), "binary": False, "content": text}


def write_file(root: Path, path: str, content: str) -> dict[str, Any]:
    target = resolve_cwd_path(path, root, for_write=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Revalidate after creating parents so a newly introduced symlink cannot escape.
    target = resolve_cwd_path(target, root, for_write=True)
    target.write_text(content, encoding="utf-8")
    return {"path": target.relative_to(root).as_posix(), "bytes_written": len(content.encode("utf-8"))}


def edit_file(root: Path, path: str, old_text: str, new_text: str) -> dict[str, Any]:
    if not old_text:
        raise ValueError("old_text must not be empty")
    target = resolve_cwd_path(path, root, for_write=True)
    content = target.read_text(encoding="utf-8")
    occurrences = content.count(old_text)
    if occurrences == 0:
        raise ValueError("The requested text was not found")
    if occurrences > 1:
        raise ValueError("The requested text is ambiguous")
    updated = content.replace(old_text, new_text, 1)
    target.write_text(updated, encoding="utf-8")
    return {"path": target.relative_to(root).as_posix(), "replacements": 1}


def search_code(root: Path, query: str, regex: bool = False, extensions: list[str] | None = None, exclude: list[str] | None = None) -> list[dict[str, Any]]:
    if not query:
        raise ValueError("query must not be empty")
    pattern = re.compile(query) if regex else None
    extensions = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in (extensions or [])}
    excludes = exclude or []
    matches: list[dict[str, Any]] = []
    for file in root.rglob("*"):
        if file.is_symlink() or not file.is_file():
            continue
        rel = file.relative_to(root).as_posix()
        if any(fnmatch.fnmatch(rel, item) or fnmatch.fnmatch(file.name, item) for item in excludes):
            continue
        if extensions and file.suffix.lower() not in extensions:
            continue
        try:
            safe = resolve_cwd_path(file, root)
            data = safe.read_bytes()
            if b"\x00" in data:
                continue
            lines = data.decode("utf-8", errors="replace").splitlines()
        except (OSError, ValueError):
            continue
        for number, line in enumerate(lines, start=1):
            found = pattern.search(line) if pattern else (query in line)
            if found:
                matches.append({"path": rel, "line": number, "text": line})
    return matches
