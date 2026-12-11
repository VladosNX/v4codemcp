from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import uvicorn
from fastmcp import FastMCP

from .auth import read_or_create_token, token_matches
from .config import AppConfig, TOKEN_PATH, ensure_config
from .logging_setup import configure_logging
from .tools import browser, filesystem, terminal
from .utils.process_manager import ProcessManager

logger = logging.getLogger("v4codemcp")
MAX_HTTP_BODY = 1_000_000


class RequestGuard:
    def __init__(self, app, *, config: AppConfig, token: str):
        self.app = app
        self.config = config
        self.token = token

    def _valid_host(self, host_header: str | None) -> bool:
        if not host_header:
            return False
        try:
            parsed = urlsplit("//" + host_header)
            host = parsed.hostname
            port = parsed.port
        except ValueError:
            return False
        if not host:
            return False
        configured = self.config.server.host.lower()
        allowed = {configured}
        if configured in {"localhost", "127.0.0.1", "::1", "0.0.0.0", "::"}:
            allowed.update({"localhost", "127.0.0.1", "::1"})
        allowed.update(item.lower().rstrip(".") for item in self.config.server.allowed_hosts)
        return host.lower().rstrip(".") in allowed and (port is None or port == self.config.server.port)

    def _authorized(self, query_string: bytes) -> bool:
        if not self.config.security.authentication:
            return True
        try:
            values = parse_qs(query_string.decode("ascii", errors="strict"), keep_blank_values=True).get("token", [])
        except (UnicodeDecodeError, ValueError):
            return False
        return len(values) == 1 and token_matches(self.token, values[0])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin1").lower(): value.decode("latin1") for key, value in scope.get("headers", [])}
        if not self._authorized(scope.get("query_string", b"")) or not self._valid_host(headers.get("host")):
            logger.warning("Rejected unauthenticated or invalid-host HTTP request")
            await self._response(send, 401, b"Unauthorized")
            return
        origin = headers.get("origin")
        if origin:
            try:
                parsed_origin = urlsplit(origin)
                origin_host = parsed_origin.hostname
                request_host = urlsplit("//" + headers.get("host", "")).hostname
            except ValueError:
                origin_host = request_host = None
                parsed_origin = None
            if (
                not parsed_origin
                or parsed_origin.scheme not in {"http", "https"}
                or not origin_host
                or not request_host
                or origin_host.lower().rstrip(".") != request_host.lower().rstrip(".")
                or not self._valid_host(parsed_origin.netloc)
            ):
                logger.warning("Rejected HTTP request with invalid Origin")
                await self._response(send, 403, b"Forbidden")
                return
        content_length = headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > MAX_HTTP_BODY:
                    await self._response(send, 413, b"Request too large")
                    return
            except ValueError:
                await self._response(send, 400, b"Invalid Content-Length")
                return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_HTTP_BODY:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
            logger.info("Accepted HTTP request")
        except _BodyTooLarge:
            await self._response(send, 413, b"Request too large")

    @staticmethod
    async def _response(send, status: int, body: bytes):
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


class _BodyTooLarge(Exception):
    pass


def build_mcp(config: AppConfig, manager: ProcessManager, root: Path, lifespan=None) -> FastMCP:
    server = FastMCP("v4codemcp", lifespan=lifespan)

    @server.tool()
    async def list_files(path: str = ".", max_depth: int = 2, exclude: list[str] | None = None) -> list[dict[str, str]]:
        """List files and directories under the server CWD."""
        logger.info("Tool invoked: list_files")
        return filesystem.list_files(root, path, max_depth, exclude)

    @server.tool()
    async def read_file(path: str, start_line: int | None = None, end_line: int | None = None) -> dict[str, Any]:
        """Read a UTF-8 text file or report that it is binary."""
        logger.info("Tool invoked: read_file")
        return filesystem.read_file(root, path, start_line, end_line, config.execution.max_output_size)

    @server.tool()
    async def write_file(path: str, content: str) -> dict[str, Any]:
        """Create or fully replace a file under the server CWD."""
        logger.info("Tool invoked: write_file")
        return filesystem.write_file(root, path, content)

    @server.tool()
    async def edit_file(path: str, old_text: str, new_text: str) -> dict[str, Any]:
        """Replace one unique text fragment in a file."""
        logger.info("Tool invoked: edit_file")
        return filesystem.edit_file(root, path, old_text, new_text)

    @server.tool()
    async def search_code(query: str, regex: bool = False, extensions: list[str] | None = None, exclude: list[str] | None = None) -> list[dict[str, Any]]:
        """Search text or regular expressions in files under the server CWD."""
        logger.info("Tool invoked: search_code")
        return filesystem.search_code(root, query, regex, extensions, exclude)

    @server.tool()
    async def run_command(command: list[str], cwd: str | None = None, timeout: int | None = None) -> dict[str, Any]:
        """Run an argument-list command under the server CWD."""
        logger.info("Tool invoked: run_command")
        return await terminal.run_command(manager, command, cwd, timeout)

    @server.tool()
    async def start_process(command: list[str], cwd: str | None = None) -> dict[str, Any]:
        """Start a long-running process and return its process ID."""
        logger.info("Tool invoked: start_process")
        return await terminal.start_process(manager, command, cwd)

    @server.tool()
    async def get_process(process_id: str) -> dict[str, Any]:
        """Get a process status and captured output."""
        logger.info("Tool invoked: get_process")
        return await terminal.get_process(manager, process_id)

    @server.tool()
    async def stop_process(process_id: str, force: bool = False) -> dict[str, Any]:
        """Stop a process started through this server."""
        logger.info("Tool invoked: stop_process")
        return await terminal.stop_process(manager, process_id, force)

    @server.tool()
    async def start_dev_server(command: list[str], cwd: str | None = None, port: int | None = None) -> dict[str, Any]:
        """Start a development server process."""
        logger.info("Tool invoked: start_dev_server")
        return await terminal.start_dev_server(manager, command, cwd, port)

    @server.tool()
    async def browser_open(url: str) -> dict[str, Any]:
        """Check availability and page title of a local URL."""
        logger.info("Tool invoked: browser_open")
        return await browser.browser_open(url)

    @server.tool()
    async def take_screenshot(url: str, output_path: str) -> dict[str, str]:
        """Capture a local page screenshot at a path under the server CWD."""
        logger.info("Tool invoked: take_screenshot")
        return await browser.take_screenshot(root, url, output_path)

    @server.tool()
    async def get_errors() -> list[dict[str, str]]:
        """Get stderr captured from processes started through this server."""
        logger.info("Tool invoked: get_errors")
        return await terminal.get_errors(manager)

    return server


def create_app(config: AppConfig, token: str, root: Path | None = None):
    working_root = (root or Path.cwd()).resolve()
    manager = ProcessManager(working_root, config)

    @asynccontextmanager
    async def lifespan(_server):
        logger.info("MCP server started")
        try:
            yield {}
        finally:
            await manager.stop_all()
            logger.info("MCP server stopped")

    mcp = build_mcp(config, manager, working_root, lifespan=lifespan)
    app = mcp.http_app(max_request_body_size=MAX_HTTP_BODY)
    return RequestGuard(app, config=config, token=token), manager


async def serve(config: AppConfig | None = None) -> None:
    config = config or ensure_config()
    configure_logging(config.logging)
    token, is_new = read_or_create_token(TOKEN_PATH)
    if is_new:
        display_host = f"[{config.server.host}]" if ":" in config.server.host else config.server.host
        print("Generated v4codemcp access token (shown once):")
        print(token)
        print(f"MCP endpoint: http://{display_host}:{config.server.port}/mcp?token=<token>")
    app, _manager = create_app(config, token)
    uv_config = uvicorn.Config(
        app,
        host=config.server.host,
        port=config.server.port,
        log_level=config.logging.level.lower(),
        access_log=False,
    )
    await uvicorn.Server(uv_config).serve()


def main_server() -> None:
    asyncio.run(serve())
