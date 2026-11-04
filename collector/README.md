# Endpoint collector (MVP)

The agent reads Linux `journald` SSH records or Windows Security logon events,
keeps a local cursor/record ID, sends batches over HTTPS, and heartbeats every
poll cycle. The one-time bearer token is issued by `POST /api/collectors/provision`
for an authenticated tenant administrator. Provisioning requires an approved
mapping for `sshd_auth` or `winsec_logon`.

## Provision and install

1. Ensure the tenant has approved mapping rules for `sshd_auth` and/or
   `winsec_logon`.
2. Call the provision endpoint from an authenticated admin session with
   `source_key`, `collector_key`, `host_name`, `os_name`, and optionally
   `expected_interval_sec`. Save the returned token; it is shown once.
3. Install Python 3.12+ and `httpx` on the endpoint, then set:

```powershell
$env:AES_URL="https://your-server"
$env:AES_COLLECTOR_TOKEN="one-time-provisioned-token"
python .\collector\agent.py
```

On Linux, run as a service account with permission to read the system journal:

```sh
export AES_URL="https://your-server"
export AES_COLLECTOR_TOKEN="one-time-provisioned-token"
python3 collector/agent.py
```

On Linux set `AES_SOURCE=sshd_auth` (default); on Windows set
`AES_SOURCE=winsec_logon` (default). Linux uses journald by default; set
`AES_LINUX_MODE=file` and optionally `AES_SYSLOG_FILE=/var/log/auth.log` to
tail a traditional syslog file. On Windows, run with an account permitted to
read the Security event log. The collector persists its checkpoint in
`~/.aes-collector/state.json` or `AES_STATE_DIR`. Keep this directory across
restarts. `GET /api/collectors` returns tenant-scoped collector status and
computes online/offline from `expected_interval_sec`.

For production, use HTTPS and install the process under the OS service manager
(systemd on Linux, Task Scheduler or a Windows service wrapper on Windows).
