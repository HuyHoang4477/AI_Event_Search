export const mockEvents = [
  {
    id: "evt-1001",
    timestamp: "2026-08-21T08:40:00Z",
    severity: "High",
    source: "sysmon",
    user: "alice",
    host: "ws-24",
    ip: "10.8.21.24",
    description: "PowerShell started from Office child process chain."
  },
  {
    id: "evt-1002",
    timestamp: "2026-08-21T08:52:00Z",
    severity: "Medium",
    source: "zeek",
    user: "svc-backup",
    host: "srv-11",
    ip: "10.8.11.5",
    description: "Rare outbound connection to newly observed domain."
  },
  {
    id: "evt-1003",
    timestamp: "2026-08-21T09:12:00Z",
    severity: "Critical",
    source: "sysmon",
    user: "bob",
    host: "dc-01",
    ip: "10.8.1.10",
    description: "Credential dump pattern detected from LSASS access."
  },
  {
    id: "evt-1004",
    timestamp: "2026-08-21T09:45:00Z",
    severity: "Low",
    source: "zeek",
    user: "charlie",
    host: "ws-09",
    ip: "10.8.21.9",
    description: "Beacon-like periodic HTTPS traffic with low confidence."
  }
];

export const dashboardStats = [
  { label: "Top IP", value: "10.8.1.10" },
  { label: "Top User", value: "bob" },
  { label: "Top Host", value: "dc-01" },
  { label: "Open Alerts", value: "14" }
];

export const auditRows = [
  {
    id: "aud-001",
    user: "alice",
    prompt: "Find suspicious PowerShell activity in the last 24h",
    dsl: "event.module:sysmon AND process.name:powershell.exe",
    latency: "420 ms",
    resultCount: 12
  },
  {
    id: "aud-002",
    user: "bob",
    prompt: "Show lateral movement from dc-01",
    dsl: "host.name:dc-01 AND (event.action:logon OR process.parent.name:wmic.exe)",
    latency: "610 ms",
    resultCount: 8
  }
];
