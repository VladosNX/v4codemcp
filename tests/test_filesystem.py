from pathlib import Path

import pytest

from v4codemcp.tools.filesystem import edit_file, list_files, read_file, search_code, write_file


def test_file_operations_stay_under_root(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    write_file(root, "nested/file.py", "value = 1\n")
    assert read_file(root, "nested/file.py")["content"] == "value = 1\n"
    assert edit_file(root, "nested/file.py", "1", "2")["replacements"] == 1
    assert search_code(root, "value") == [{"path": "nested/file.py", "line": 1, "text": "value = 2"}]
    assert list_files(root, max_depth=1)


def test_edit_requires_one_unique_match(tmp_path: Path):
    root = tmp_path
    (root / "file.txt").write_text("same same", encoding="utf-8")
    with pytest.raises(ValueError, match="ambiguous"):
        edit_file(root, "file.txt", "same", "other")
    with pytest.raises(ValueError, match="not found"):
        edit_file(root, "file.txt", "missing", "other")


def test_binary_file_is_reported(tmp_path: Path):
    (tmp_path / "binary.dat").write_bytes(b"\x00\x01")
    result = read_file(tmp_path, "binary.dat")
    assert result["binary"] is True
    assert result["size"] == 2


def test_path_traversal_and_escaping_symlink_are_rejected(tmp_path: Path):
    root = tmp_path / "project"
    outside = tmp_path / "outside.txt"
    root.mkdir()
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(ValueError, match="outside"):
        read_file(root, "../outside.txt")
    link = root / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are unavailable")
    with pytest.raises(ValueError, match="outside"):
        read_file(root, "link.txt")


def test_write_rejects_dangling_symlink_to_outside(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    link = root / "link.txt"
    try:
        link.symlink_to(tmp_path / "missing-outside.txt")
    except OSError:
        pytest.skip("symlinks are unavailable")
    with pytest.raises(ValueError, match="outside"):
        write_file(root, "link.txt", "not written")
