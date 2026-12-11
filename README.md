# v4codemcp

## Это экспериментальный проект!

Привет :) Спасибо, что зашел сюда!

> Данный проект - эксперимент, предназначенный для попытки создать способ безлимитного вайбкодинга через браузерные нейросети. Эксперимент удался, но программа пока что сырая - нужно больше тестировать и дорабатывать. **Если вдруг захочется - Pull Request'ы всегда очень приветствуются!**

v4codemcp is a local Model Context Protocol server for coding agents, built with FastMCP. It exposes tools for files, command execution, managed processes, and local browser diagnostics. Git tools are deferred to a later release.

## Requirements

- Python 3.12 or newer
- Chromium installed through Playwright for screenshot capture

## Install

From the project directory:

```sh
python -m pip install -e .
```

The package also supports a regular installation with `python -m pip install .`.

## Configure and run

Run `v4codemcp init` once to create the YAML configuration and private token. The token is printed to the local terminal only when it is first generated.

Start the server in the foreground with:

```sh
v4codemcp
```

The server stays active while this process runs and stops when the process exits. It listens on `127.0.0.1:8000` by default. The MCP endpoint is `http://127.0.0.1:8000/mcp?token=<token>`.

Configuration is stored at `~/.config/v4codemcp/config.yaml`; the token is stored separately at `~/.config/v4codemcp/token`. The configuration directory is mode `0700`; both files use mode `0600`.

Other CLI commands:

- `v4codemcp config` prints the validated configuration.
- `v4codemcp token` reports whether a token is configured without printing it.
- `v4codemcp rotate-token` replaces the token and prints the new token locally.

The default YAML configuration is:

```yaml
server:
  host: "127.0.0.1"
  port: 8000
  allowed_hosts: []
security:
  authentication: true
  filesystem_isolation: true
  command_execution: true
  docker_sandbox: false
  allowed_commands: []
  denied_commands:
    - sudo
    - su
    - pkexec
    - doas
    - reboot
    - shutdown
    - poweroff
    - mount
    - umount
execution:
  default_timeout: 60
  max_timeout: 300
  max_output_size: 100000
  max_concurrent_processes: 5
logging:
  enabled: true
  level: INFO
```

An empty `allowed_commands` list leaves commands available except those in `denied_commands`. If it contains entries, only listed executable names can run; an entry in that list can explicitly permit a name also present in `denied_commands`. Commands are always passed as argument lists without a shell. Command execution is refused when the server runs as root.

Docker sandboxing is not implemented in this release. Setting `docker_sandbox: true` causes process tools to refuse execution.

## File access and security

The process CWD is the root for filesystem and process working directories. Relative paths resolve from this root. Absolute paths are accepted only when they remain under it. Path traversal, symlinks that escape the root, system paths, and the user's `.ssh`, `.gnupg`, and `.config` paths are denied.

The HTTP server checks the token on each request, validates Host and Origin, and rejects request bodies larger than 1 MB. The token is passed as a `?token=...` query parameter to support MCP clients that cannot configure an Authorization header. Uvicorn access logging is disabled to avoid logging query strings. The server binds to loopback by default; the token does not provide network encryption or operating-system process isolation.

When a reverse proxy such as ngrok forwards requests, add its exact public hostname to `server.allowed_hosts`. The app continues checking that value on both Host and Origin.

The process manager captures bounded stdout and stderr, enforces timeouts and the configured concurrent process limit, and terminates managed child process groups when the server exits. The server is not a Docker sandbox.

## MCP tools

- `list_files`, `read_file`, `write_file`, `edit_file`, `search_code`
- `run_command`
- `start_process`, `get_process`, `stop_process`, `start_dev_server`
- `browser_open`, `take_screenshot`
- `get_errors`

Browser tools accept localhost URLs only. Screenshot paths are constrained to the server CWD. Install the browser binary with `python -m playwright install chromium`.

## Development

Install the project in editable mode, then run the test suite with pytest from the project directory:

```sh
python -m pip install -e '.[test]'
python -m pytest
```
