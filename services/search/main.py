from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from database import client
from query_builder import build_filtered_query


app = FastAPI(
    title="SOC Search Service",
    version="0.1.0",
)


class Filter(BaseModel):
    field: str
    op: str
    value: str


class SearchRequest(BaseModel):
    filters: list[Filter] = []

    time_from: str
    time_to: str

    limit: int = 200
    offset: int = 0


@app.get("/health")
def health():
    result = client.query("SELECT 1")

    return {
        "status": "ok",
        "clickhouse": result.result_rows[0][0],
    }


@app.post("/search")
def search(request: SearchRequest):

    if request.limit < 1 or request.limit > 1000:
        raise HTTPException(
            status_code=400,
            detail="limit must be between 1 and 1000",
        )

    if request.offset < 0:
        raise HTTPException(
            status_code=400,
            detail="offset must be >= 0",
        )

    try:
        sql, params = build_filtered_query(
            filters=[
                filter_item.model_dump()
                for filter_item in request.filters
            ],
            time_from=request.time_from,
            time_to=request.time_to,
            limit=request.limit,
            offset=request.offset,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    result = client.query(
        sql,
        parameters=params,
    )

    rows = [
        dict(zip(result.column_names, row))
        for row in result.result_rows
    ]

    return {
        "count": len(rows),
        "results": rows,
    }