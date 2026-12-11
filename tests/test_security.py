from pathlib import Path

import pytest

from v4codemcp.config import AppConfig
from v4codemcp.security import PathAccessError, resolve_cwd_path, validate_working_directory
from v4codemcp.utils.process_manager import ProcessManager


def test_sensitive_paths_are_denied(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    with pytest.raises(PathAccessError):
        resolve_cwd_path("/etc/passwd", root)


def test_process_working_directory_cannot_escape_cwd(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    with pytest.raises(PathAccessError):
        validate_working_directory("../", root)


def test_denied_command_policy():
    root = Path.cwd()
    manager = ProcessManager(root, AppConfig())
    with pytest.raises(PermissionError):
        manager._validate_command(["sudo", "id"])
