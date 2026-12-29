# Solus local MCP (Phase 1)

The brain starts an HTTP JSON-RPC server on **127.0.0.1 only**. A random bearer
token is written to the Solus data directory (`mcp.token`). The port is written
to `mcp.endpoint.json`. The token is never printed in the UI log.

## Auth

```
Authorization: Bearer <token from mcp.token>
```

Requests without that header receive HTTP 401, including `GET /health`.
The server binds only to `127.0.0.1` and rejects other Host or Origin values.

## Methods

- `initialize`
- `tools/list`
- `tools/call`

## Tools

| Tool | What it does |
| --- | --- |
| `solus_status` | Session status: dry-run, models, running flag. |
| `solus_screenshot` | Screen capture with password fields blacked out. |
| `solus_stop` | Stop the current task. |
| `solus_run_task` | Run a typed task. Phase 1 defaults MCP runs to dry-run. Live runs still honor confirmations; no answer = deny. |

Example:

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"solus_status","arguments":{}}}
```

Grok Bot hookup is a stub in Phase 1 and is completed in Phase 4.
