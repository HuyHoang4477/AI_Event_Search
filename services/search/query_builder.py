from typing import Any


ALLOWED_FIELDS = {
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
}


ALLOWED_OPS = {
    "=",
    "!=",
    ">",
    "<",
    ">=",
    "<=",
    "LIKE",
    "IN",
}


def build_filtered_query(
    filters: list[dict],
    time_from: str,
    time_to: str,
    limit: int = 200,
    offset: int = 0,
):
    where_clauses = [
        "`@timestamp` BETWEEN {tf:DateTime64} AND {tt:DateTime64}"
    ]

    params: dict[str, Any] = {
        "tf": time_from,
        "tt": time_to,
    }

    for i, filter_item in enumerate(filters):
        field = filter_item["field"]
        op = filter_item["op"]
        value = filter_item["value"]

        if field not in ALLOWED_FIELDS:
            raise ValueError(
                f"Invalid field: {field}"
            )

        if op not in ALLOWED_OPS:
            raise ValueError(
                f"Invalid operator: {op}"
            )

        key = f"v{i}"

        where_clauses.append(
            f"{field} {op} {{{key}:String}}"
        )

        params[key] = value

    sql = f"""
        SELECT
            event_id,
            `@timestamp`,
            event_dataset,
            event_category,
            event_action,
            event_severity,
            source_ip,
            destination_ip,
            source_port,
            destination_port,
            user_name,
            host_name,
            process_name,
            process_command_line,
            message
        FROM soc.events
        WHERE {' AND '.join(where_clauses)}
        ORDER BY `@timestamp` DESC
        LIMIT {limit}
        OFFSET {offset}
    """

    return sql, params