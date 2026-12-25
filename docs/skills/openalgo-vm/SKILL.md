---
name: openalgo-vm
description: Check scheduled OpenAlgo on a systemd VM, investigate unexpected downtime or first-run prompts, and verify Zerodha auto-login separately from dashboard authentication.
---

# OpenAlgo VM operations

## Check the schedule first

For the scheduled deployment, use Asia/Kolkata (IST). Verify the installed units before diagnosing downtime.

| Unit | Expected behavior |
| --- | --- |
| `openalgo-start.timer` | 08:00 Monday through Friday, including weekday exchange holidays |
| `openalgo-start.service` | Boot recovery on weekdays from 08:00 inclusive to 17:30 exclusive. Runs the deployment start helper. |
| `openalgo-stop.timer` | 17:30 every day. Stops the application service. The VM and proxy stay up. |

```sh
date
systemctl list-timers --all openalgo-start.timer openalgo-stop.timer
systemctl is-enabled openalgo-start.timer openalgo-stop.timer openalgo-start.service
systemctl cat openalgo-start.timer openalgo-stop.timer openalgo-start.service
systemctl show openalgo.service -p ActiveState -p Result -p WorkingDirectory -p ActiveEnterTimestamp
```

A proxy error outside the service window can be scheduled downtime. Before any authorized start, check that another machine is not running the same trading account. The start helper can update the checkout. Review its behavior before invoking it. Preserve the global trading mode and each strategy override independently.

## Distinguish three checks

1. **Application readiness.** Check the local HTTP response and the external HTTPS proxy. A page load alone says nothing about broker access.
2. **Dashboard account.** GET `/auth/check-setup` should report `needs_setup=false` after migration. If true, verify the working directory, database and matching environment before creating any user. Keep SQLite WAL state with its database or use SQLite backup. Verify Historify separately.
3. **Zerodha session.** Check the saved broker auto-login toggle and primary credential availability. The boot worker in `services/broker_auto_login_watcher.py` probes the existing session and can reuse it. A new login can be deferred until the configured earliest time. The periodic watcher also checks trading days and hours. Child accounts require separate enablement. Verify a read-only broker session probe before reporting success. A stored token or running watcher alone is insufficient. Dashboard sign-in remains separate.

## Code is read-only during monitoring

Do not expose secrets, full logs, account identifiers or tokens. Do not place test orders, enable extra accounts or repeatedly retry failed broker authentication. Report a failed check and its sanitized cause. Route repository changes through an issue and pull request.
