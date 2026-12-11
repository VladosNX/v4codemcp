from pathlib import Path

import pytest

from v4codemcp.config import AppConfig
from v4codemcp.utils.process_manager import ProcessManager


@pytest.mark.asyncio
async def test_timeout_must_be_within_configured_range(tmp_path: Path):
    config = AppConfig()
    config.execution.max_timeout = 2
    manager = ProcessManager(tmp_path, config)
    manager._validate_command = lambda _command: None
    with pytest.raises(ValueError, match="timeout"):
        await manager.run(["echo", "x"], timeout=3)


@pytest.mark.asyncio
async def test_command_is_terminated_when_timeout_expires(tmp_path: Path):
    config = AppConfig()
    manager = ProcessManager(tmp_path, config)
    manager._validate_command = lambda _command: None
    result = await manager.run(
        ["python", "-c", "import time; time.sleep(5)"],
        timeout=1,
    )
    assert result["timed_out"] is True
    assert result["exit_code"] is not None


@pytest.mark.asyncio
async def test_managed_process_can_be_stopped(tmp_path: Path):
    manager = ProcessManager(tmp_path, AppConfig())
    manager._validate_command = lambda _command: None
    process = await manager.start(["python", "-c", "import time; time.sleep(10)"])
    result = await manager.stop(str(process["process_id"]))
    assert result["running"] is False
    assert result["exit_code"] is not None


@pytest.mark.asyncio
async def test_run_command_rejects_cwd_outside_root(tmp_path: Path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    manager = ProcessManager(root, AppConfig())
    manager._validate_command = lambda _command: None
    with pytest.raises(ValueError, match="outside"):
        await manager.run(["echo", "x"], cwd=str(outside))


@pytest.mark.asyncio
async def test_run_command_limits_captured_output(tmp_path: Path):
    config = AppConfig()
    config.execution.max_output_size = 8
    manager = ProcessManager(tmp_path, config)
    manager._validate_command = lambda _command: None
    result = await manager.run(
        ["python", "-c", "print('x' * 100)"],
        timeout=5,
    )
    assert len(result["stdout"]) <= 9
