import json
from datetime import datetime
from pathlib import Path

import requests


INGEST_URL = "http://localhost:8080/ingest/bulk"

BATCH_SIZE = 5_000


def map_event(event: dict) -> dict:
    event_id = event.get("EventID")

    if event_id == 1:
        category = "process"
        action = "process-start"

    elif event_id == 3:
        category = "network"
        action = "connection"

    else:
        category = "other"
        action = f"event-{event_id}"

    return {
        "timestamp": parse_timestamp(event.get("UtcTime")),

        "event_dataset": "sysmon",
        "event_category": category,
        "event_action": action,

        "event_severity": 0,

        "source_ip": event.get("SourceIp", "0.0.0.0"),
        "destination_ip": event.get(
            "DestinationIp",
            "0.0.0.0"
        ),

        "source_port": event.get("SourcePort", 0),
        "destination_port": event.get(
            "DestinationPort",
            0
        ),

        "user_name": event.get("User", ""),
        "host_name": event.get("Computer", ""),

        "process_name": event.get("Image", ""),
        "process_command_line": event.get(
            "CommandLine",
            ""
        ),

        "message": "",
        "raw": json.dumps(
            event,
            ensure_ascii=False
        ),
    }


def parse_timestamp(value: str | None) -> str:
    if not value:
        return datetime.utcnow().isoformat()

    return value.replace("Z", "+00:00")


def send_batch(batch: list[dict]) -> None:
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


def load_file(file_path: str) -> None:
    batch = []

    with Path(file_path).open(
        "r",
        encoding="utf-8"
    ) as file:

        for line_number, line in enumerate(
            file,
            start=1
        ):
            line = line.strip()

            if not line:
                continue

            try:
                raw_event = json.loads(line)

                normalized_event = map_event(
                    raw_event
                )

                batch.append(
                    normalized_event
                )

                if len(batch) >= BATCH_SIZE:
                    send_batch(batch)
                    batch.clear()

            except Exception as exc:
                print(
                    f"Error at line "
                    f"{line_number}: {exc}"
                )

    if batch:
        send_batch(batch)


if __name__ == "__main__":
    load_file(
        "../../datasets/sysmon/sample.jsonl"
    )