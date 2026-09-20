"""Tầng dữ liệu của AI Event Search: chuẩn hoá log về một bộ cột chung.

Kiến trúc 3 tầng (xem docs/data_layer.md):

    datasets/raw/      log gốc, bất biến
    datasets/bronze/   đã tách dòng, chưa hiểu nghĩa      (DuckDB + Parquet)
    datasets/silver/   đã về bộ cột chung                 (DuckDB + Parquet)
    soc.soc_unified_events    bản phục vụ tra cứu         (ClickHouse)
    soc.gold_*                đếm sẵn theo phút           (ClickHouse)

Không import sẵn schema ở đây: `python -m app.data.schema` sẽ cảnh báo runpy nếu
module đã nằm trong sys.modules trước khi được thực thi.
"""
