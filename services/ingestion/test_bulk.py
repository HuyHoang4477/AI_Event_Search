import requests


events = []

for i in range(10):
    events.append({
        "timestamp": f"2026-08-11T11:{i:02d}:00.000",
        "event_dataset": "sysmon",
        "event_category": "authentication",
        "event_action": "logon-failed",
        "event_severity": 70,
        "source_ip": f"10.0.0.{i + 10}",
        "destination_ip": "192.168.1.10",
        "source_port": 50000 + i,
        "destination_port": 445,
        "user_name": "admin",
        "host_name": f"PC-{i + 1:03d}",
        "process_name": "winlogon.exe",
        "process_command_line": "",
        "message": "Failed login attempt",
        "raw": "{}"
    })


response = requests.post(
    "http://localhost:8080/ingest/bulk",
    json=events
)

print(response.status_code)
print(response.json())