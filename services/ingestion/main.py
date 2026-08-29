from fastapi import FastAPI, HTTPException
from database import client
from models import EventIn

app = FastAPI(
    title = "SOC Event Ingestion Service",
    version = "0.1.0",
)

@app.get("/health")
def health():
    result = client.query("SELECT 1")
    return {"status": "ok",
            "clickhouse": result.result_rows[0][0]}

app.post("/ingest")
def ingest_one(ev: EventIn):
    _insert_batch([ev])

    return {
        "status": "ok"
    }


@app.post("/ingest/bulk")
def ingest_bulk(events: list[EventIn]):
    if not events:
        raise HTTPException(
            status_code=400,
            detail="empty batch"
        )

    _insert_batch(events)

    return {
        "status": "ok",
        "count": len(events)
    }


def _insert_batch(events: list[EventIn]):
    # Build SQL INSERT with VALUES
    column_names = [
        "`@timestamp`",
        "event_dataset",
        "event_category",
        "event_action",
        "event_severity",
        "source_ip",
        "destination_ip",
        "source_port",
        "destination_port",
        "user_name",
        "host_name",
        "process_name",
        "process_command_line",
        "message",
        "raw",
    ]
    
    # Format values for SQL (escape single quotes in strings)
    values_list = []
    for ev in events:
        # Escape single quotes by doubling them for SQL
        def escape_sql_string(s: str) -> str:
            return s.replace("'", "''")
        
        # Format each row's values for SQL
        values = (
            f"('{ev.timestamp.isoformat()}', "
            f"'{escape_sql_string(ev.event_dataset)}', "
            f"'{escape_sql_string(ev.event_category)}', "
            f"'{escape_sql_string(ev.event_action)}', "
            f"{ev.event_severity}, "
            f"'{escape_sql_string(ev.source_ip)}', "
            f"'{escape_sql_string(ev.destination_ip)}', "
            f"{ev.source_port}, "
            f"{ev.destination_port}, "
            f"'{escape_sql_string(ev.user_name)}', "
            f"'{escape_sql_string(ev.host_name)}', "
            f"'{escape_sql_string(ev.process_name)}', "
            f"'{escape_sql_string(ev.process_command_line)}', "
            f"'{escape_sql_string(ev.message)}', "
            f"'{escape_sql_string(ev.raw)}')"
        )
        values_list.append(values)
    
    sql = f"""INSERT INTO soc.events ({', '.join(column_names)})
VALUES {', '.join(values_list)}"""
    
    # Use command() instead of query() for INSERT
    client.command(sql)