from __future__ import annotations

import asyncio
import logging
import os
import shlex
import signal
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..config import AppConfig
from ..security import validate_working_directory

logger = logging.getLogger("v4codemcp.processes")


@dataclass
class ManagedProcess:
    process_id: str
    process: asyncio.subprocess.Process
    command: list[str]
    cwd: Path
    max_output: int
    stdout: bytearray = field(default_factory=bytearray)
    stderr: bytearray = field(default_factory=bytearray)
    stdout_task: asyncio.Task | None = None
    stderr_task: asyncio.Task | None = None


class ProcessManager:
    def __init__(self, root: Path, config: AppConfig):
        self.root = root.resolve()
        self.config = config
        self.processes: dict[str, ManagedProcess] = {}
        self._lock = asyncio.Lock()
        self._running_commands = 0
        self._command_processes: dict[int, asyncio.subprocess.Process] = {}

    def _validate_command(self, command: list[str]) -> None:
        if self.config.security.docker_sandbox:
            raise RuntimeError("Docker sandbox execution is not implemented; set security.docker_sandbox to false")
        if not command or not all(isinstance(part, str) and part for part in command):
            raise ValueError("command must be a non-empty list of strings")
        name = Path(command[0]).name
        denied = {item.casefold() for item in self.config.security.denied_commands}
        allowed = {item.casefold() for item in self.config.security.allowed_commands}
        explicitly_allowed = name.casefold() in allowed
        if name.casefold() in denied and not explicitly_allowed:
            raise PermissionError(f"Command is denied by server policy: {name}")
        if allowed and not explicitly_allowed:
            raise PermissionError(f"Command is not in the server allowlist: {name}")
        if os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() == 0:
            raise PermissionError("Command execution is disabled when the MCP server runs as root")

    @staticmethod
    def _child_environment() -> dict[str, str]:
        safe_names = {
            "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR",
            "TEMP", "TMP", "SYSTEMROOT", "WINDIR",
        }
        return {key: value for key, value in os.environ.items() if key.upper() in safe_names}

    async def _capture(self, reader: asyncio.StreamReader | None, target: bytearray, limit: int) -> None:
        if reader is None:
            return
        while chunk := await reader.read(8192):
            target.extend(chunk)
            if len(target) > limit:
                del target[: len(target) - limit]

    async def run(self, command: list[str], cwd: str | None = None, timeout: int | None = None) -> dict[str, object]:
        if not self.config.security.command_execution:
            raise PermissionError("Command execution is disabled in configuration")
        self._validate_command(command)
        workdir = validate_working_directory(cwd, self.root)
        seconds = self.config.execution.default_timeout if timeout is None else timeout
        if seconds < 1 or seconds > self.config.execution.max_timeout:
            raise ValueError(f"timeout must be between 1 and {self.config.execution.max_timeout} seconds")
        async with self._lock:
            if self._active_count() + self._running_commands >= self.config.execution.max_concurrent_processes:
                raise RuntimeError("Maximum number of concurrent processes reached")
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=workdir,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._child_environment(),
                start_new_session=(os.name == "posix"),
            )
            self._running_commands += 1
            if process.pid is not None:
                self._command_processes[process.pid] = process
        logger.info("Started command process pid=%s", process.pid)
        stdout, stderr = bytearray(), bytearray()
        tasks = [
            asyncio.create_task(self._capture(process.stdout, stdout, self.config.execution.max_output_size)),
            asyncio.create_task(self._capture(process.stderr, stderr, self.config.execution.max_output_size)),
        ]
        timed_out = False
        try:
            await asyncio.wait_for(process.wait(), timeout=seconds)
        except TimeoutError:
            timed_out = True
            await self._terminate(process, force=True)
        except asyncio.CancelledError:
            await self._terminate(process, force=True)
            raise
        finally:
            await asyncio.gather(*tasks, return_exceptions=True)
            self._running_commands -= 1
            if process.pid is not None:
                self._command_processes.pop(process.pid, None)
            logger.info("Finished command process pid=%s exit_code=%s", process.pid, process.returncode)
        return {
            "command": shlex.join(command),
            "cwd": workdir.as_posix(),
            "stdout": bytes(stdout).decode("utf-8", errors="replace"),
            "stderr": bytes(stderr).decode("utf-8", errors="replace"),
            "exit_code": process.returncode,
            "timed_out": timed_out,
        }

    def _active_count(self) -> int:
        return sum(item.process.returncode is None for item in self.processes.values())

    async def start(self, command: list[str], cwd: str | None = None) -> dict[str, object]:
        if not self.config.security.command_execution:
            raise PermissionError("Command execution is disabled in configuration")
        self._validate_command(command)
        workdir = validate_working_directory(cwd, self.root)
        async with self._lock:
            if self._active_count() + self._running_commands >= self.config.execution.max_concurrent_processes:
                raise RuntimeError("Maximum number of concurrent processes reached")
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=workdir,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._child_environment(),
                start_new_session=(os.name == "posix"),
            )
            pid = uuid.uuid4().hex
            item = ManagedProcess(pid, process, command, workdir, self.config.execution.max_output_size)
            item.stdout_task = asyncio.create_task(self._capture(process.stdout, item.stdout, item.max_output))
            item.stderr_task = asyncio.create_task(self._capture(process.stderr, item.stderr, item.max_output))
            self.processes[pid] = item
        logger.info("Started managed process id=%s pid=%s", pid, process.pid)
        return {"process_id": pid, "pid": process.pid, "command": shlex.join(command), "cwd": workdir.as_posix()}

    async def get(self, process_id: str) -> dict[str, object]:
        item = self.processes.get(process_id)
        if item is None:
            raise ValueError("Unknown process_id")
        await asyncio.sleep(0)
        return {
            "process_id": process_id,
            "pid": item.process.pid,
            "running": item.process.returncode is None,
            "exit_code": item.process.returncode,
            "stdout": bytes(item.stdout).decode("utf-8", errors="replace"),
            "stderr": bytes(item.stderr).decode("utf-8", errors="replace"),
        }

    async def stop(self, process_id: str, force: bool = False) -> dict[str, object]:
        item = self.processes.get(process_id)
        if item is None:
            raise ValueError("Unknown process_id")
        if item.process.returncode is None:
            await self._terminate(item.process, force=force)
        if item.stdout_task:
            await asyncio.gather(item.stdout_task, return_exceptions=True)
        if item.stderr_task:
            await asyncio.gather(item.stderr_task, return_exceptions=True)
        logger.info("Stopped managed process id=%s", process_id)
        return {"process_id": process_id, "running": False, "exit_code": item.process.returncode}

    async def stop_all(self) -> None:
        for process in list(self._command_processes.values()):
            if process.returncode is None:
                await self._terminate(process, force=False)
        for item in list(self.processes.values()):
            if item.process.returncode is None:
                await self._terminate(item.process, force=False)
            if item.stdout_task:
                await asyncio.gather(item.stdout_task, return_exceptions=True)
            if item.stderr_task:
                await asyncio.gather(item.stderr_task, return_exceptions=True)

    async def _terminate(self, process: asyncio.subprocess.Process, force: bool = False) -> None:
        if process.returncode is not None and os.name != "posix":
            return
        try:
            if os.name == "posix" and process.pid:
                os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
            elif force:
                process.kill()
            else:
                process.terminate()
        except ProcessLookupError:
            pass
        if os.name == "posix" and process.pid and not force:
            try:
                await asyncio.wait_for(process.wait(), timeout=3)
            except TimeoutError:
                pass
            deadline = asyncio.get_running_loop().time() + 3
            while asyncio.get_running_loop().time() < deadline:
                try:
                    os.killpg(process.pid, 0)
                except ProcessLookupError:
                    return
                await asyncio.sleep(0.1)
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=3 if not force else 5)
        except TimeoutError:
            if os.name == "posix" and process.pid:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            await process.wait()
