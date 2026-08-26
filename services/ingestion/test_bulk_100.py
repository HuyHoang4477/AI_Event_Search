import requests
import time


events = []

for i in range(100):
    events.append({
        "timestamp": "2026-08-11T12:00:00.000",
        "event_dataset": "sysmon",
        "event_category": "authentication",
        "event_action": "logon-failed",
        "event_severity": 70,
        "source_ip": f"10.0.{i // 256}.{i % 256}",
        "destination_ip": "192.168.1.10",
        "source_port": 50000 + (i % 1000),
        "destination_port": 445,
        "user_name": "admin",
        "host_name": "PC-BULK",
        "process_name": "winlogon.exe",
        "process_command_line": "",
        "message": "Bulk test event",
        "raw": "{}"
    })


start = time.perf_counter()

response = requests.post(
    "http://localhost:8080/ingest/bulk",
    json=events
)

elapsed = time.perf_counter() - start

print("status:", response.status_code)
print("response:", response.json())
print("time:", elapsed, "seconds")