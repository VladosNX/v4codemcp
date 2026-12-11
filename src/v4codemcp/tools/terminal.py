from ..utils.process_manager import ProcessManager


async def run_command(manager: ProcessManager, command: list[str], cwd: str | None = None, timeout: int | None = None) -> dict[str, object]:
    return await manager.run(command, cwd=cwd, timeout=timeout)


async def start_process(manager: ProcessManager, command: list[str], cwd: str | None = None) -> dict[str, object]:
    return await manager.start(command, cwd=cwd)


async def get_process(manager: ProcessManager, process_id: str) -> dict[str, object]:
    return await manager.get(process_id)


async def stop_process(manager: ProcessManager, process_id: str, force: bool = False) -> dict[str, object]:
    return await manager.stop(process_id, force=force)


async def start_dev_server(manager: ProcessManager, command: list[str], cwd: str | None = None, port: int | None = None) -> dict[str, object]:
    result = await manager.start(command, cwd=cwd)
    if port is not None:
        if not 1 <= port <= 65535:
            await manager.stop(str(result["process_id"]), force=True)
            raise ValueError("port must be between 1 and 65535")
        result["port"] = port
    return result


async def get_errors(manager: ProcessManager) -> list[dict[str, str]]:
    errors = []
    for process_id in list(manager.processes):
        state = await manager.get(process_id)
        stderr = str(state["stderr"])
        if stderr:
            errors.append({"process_id": process_id, "stderr": stderr})
    return errors
