# Contract: Gateway service, configuration and web ↔ gateway channel

## Process

- **Command**: `python manage.py run_ebkn_gateway [--port 8770]`. It is a long-running
  asyncio server and **must run as exactly one replica**, because it owns every
  terminal socket and the per-terminal request queue.
- **Compose**: a new service, `ebkn`. Same build, same env and media volume as `web`.
  - `HORILLA_SKIP_RELEASE_TASKS=1`: web owns migrate/collectstatic.
  - Healthcheck: `python manage.py run_ebkn_gateway --check`, which verifies that the
    heartbeat row written every 30 s is fresh.
  - Development: publish `8770:8770` so LAN terminals can connect.
  - Production overlay: no published port. nginx serves:

    ```
    location /ebkn/ { proxy_pass http://ebkn:8770/; proxy_http_version 1.1;
      proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";
      proxy_read_timeout 120s; client_max_body_size 2m; }
    ```
- **Optional module**: the service starts only if `biometric` is installed. With
  `HORILLA_DISABLED_APPS` containing `biometric` it exits 0 with a log line. This
  feature does not add `biometric` to `OPTIONAL_APPS`.

## Settings

All of these are documented in `.env.dist`:

- `HORILLA_EBKN_SNAPSHOT_DAYS` (default 90);
- `HORILLA_EBKN_PORT` (8770);
- `HORILLA_EBKN_MAX_MESSAGE_BYTES` (2 MiB);
- `HORILLA_EBKN_REQUEST_TIMEOUT` (10).

## Web → gateway

The database is the queue (research R2):

| Trigger (web) | Row written | Gateway action |
|---|---|---|
| Employee mapped, unmapped, renamed, (de)activated or deleted; face photo changed | `EbknUserSync` upsert (`with_photo` when the photo changed) | `SetUserData` (+ face) or `Delete`, when the terminal is online |
| Admin: sync time / fetch logs / import users | `EbknCommand(kind, args)` | Run it, then write `status` and `result` |
| Admin: approve / block / unblock | `EbknTerminal.state` changes | Block closes the socket. Approve lets a pending, held socket's next Login succeed. |

- **Wake-up**: `redis.publish("ebkn:wake", terminal_id)` when Redis is configured. The
  gateway also polls every 5 s.
- **Reconnect**: when a terminal logs in, its whole `EbknUserSync` queue is drained
  (FR-016).

## Scheduler (existing `run_scheduler`)

- `biometric.scheduler.trim_ebkn_snapshots`: daily; deletes snapshots older than
  `HORILLA_EBKN_SNAPSHOT_DAYS`.
- `poll_biometric_devices` keeps skipping `machine_type == "ebkn"`, because EBKN pushes
  its data.
