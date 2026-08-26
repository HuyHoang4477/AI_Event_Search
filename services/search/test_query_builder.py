from query_builder import build_filtered_query


sql, params = build_filtered_query(
    filters=[
        {
            "field": "password",
            "op": "=",
            "value": "123",
        }
    ],
    time_from="2026-08-11 00:00:00",
    time_to="2026-08-12 00:00:00",
)