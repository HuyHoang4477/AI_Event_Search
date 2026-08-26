import json
from datetime import datetime, timezone
from pathlib import Path

import requests

INGEST_URL = "http://localhost:8080/ingest/bulk"

BATCH_SIZE = 5_000


def parse_timestamp(value: str) -> str:
    timestamp = float(value)

    dt = datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    )
    
    # Adjust to recent date (add ~1 year to make it 2026)
    # Original timestamp is 2025-08-11, add ~1 year to get to 2026-08-13
    from datetime import timedelta
    dt = dt + timedelta(days=367)

    return dt.isoformat()


def parse_zeek_file(file_path: str):
    fields = None

    with Path(file_path).open(
        "r",
        encoding="utf-8",
    ) as file:

        for line_number, line in enumerate(
            file,
            start=1,
        ):
            line = line.rstrip("\n")

            if not line:
                continue

            if line.startswith("#fields"):
                fields = line[len("#fields"):].strip().split()
                continue

            if line.startswith("#"):
                continue

            if fields is None:
                raise ValueError(
                    "Missing #fields definition"
                )

            values = line.split("\t")

            if len(values) != len(fields):
                raise ValueError(
                    f"Line {line_number}: "
                    f"expected {len(fields)} fields, "
                    f"got {len(values)}"
                )

            yield dict(zip(fields, values))


def normalize_event(event: dict) -> dict:
    service = event.get("service")

    if service in ("dns", "http", "ssl", "ssh"):
        action = service
    elif service in ("-", "(empty)", None):
        action = "connection"
    else:
        action = service

    return {
        "timestamp": parse_timestamp(
            event["ts"]
        ),

        "event_dataset": "zeek",
        "event_category": "network",
        "event_action": action,

        "event_severity": 0,

        "source_ip": normalize_ip(
            event.get("id.orig_h")
        ),

        "destination_ip": normalize_ip(
            event.get("id.resp_h")
        ),

        "source_port": normalize_port(
            event.get("id.orig_p")
        ),

        "destination_port": normalize_port(
            event.get("id.resp_p")
        ),

        "user_name": "",
        "host_name": "",

        "process_name": "",
        "process_command_line": "",

        "message": build_message(event),

        "raw": json.dumps(
            event,
            ensure_ascii=False,
        ),
    }


def normalize_ip(value):
    if not value or value == "-":
        return "0.0.0.0"

    return value


def normalize_port(value):
    if not value or value == "-":
        return 0

    return int(value)


def build_message(event: dict) -> str:
    service = event.get("service", "")

    return (
        f"Zeek connection "
        f"{event.get('id.orig_h', '')}:"
        f"{event.get('id.orig_p', '')} -> "
        f"{event.get('id.resp_h', '')}:"
        f"{event.get('id.resp_p', '')} "
        f"service={service}"
    )


def send_batch(batch: list[dict]):
    response = requests.post(
        INGEST_URL,
        json=batch,
        timeout=30,
    )

    response.raise_for_status()

    result = response.json()

    print(
        f"Inserted batch: "
        f"{result.get('count', 0)} events"
    )


def load_file(file_path: str):
    batch = []

    for event in parse_zeek_file(file_path):

        normalized = normalize_event(event)

        batch.append(normalized)

        if len(batch) >= BATCH_SIZE:
            send_batch(batch)
            batch.clear()

    if batch:
        send_batch(batch)


if __name__ == "__main__":
    load_file(
        "../../datasets/zeek/conn.log"
    )