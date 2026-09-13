"""
scripts/data_ingest/load_to_clickhouse.py
------------------------------------------
Nạp dữ liệu CIC-IDS đã map sang ECS (Parquet) vào bảng net_ids.network_traffic
hoặc soc.network_traffic trên ClickHouse.

Yêu cầu: pip install clickhouse-connect pandas pyarrow

Cách chạy:
    python load_to_clickhouse.py --csv ../../datasets/silver/cicids2017_18cols.parquet \
        --host localhost --port 8123 --database soc --table network_traffic
"""

import argparse
import sys

import clickhouse_connect
import pandas as pd
import pyarrow.parquet as pq

# Thứ tự & tên cột PHẢI khớp chính xác với schema dict / DDL trong init.sql.
EXPECTED_COLUMNS = {
    "timestamp": "datetime",
    "source.ip": "string",
    "source.port": "int",
    "source.packets": "int",
    "source.bytes": "int",
    "destination.ip": "string",
    "destination.port": "int",
    "destination.packets": "int",
    "destination.bytes": "int",
    "network.transport": "string",
    "event.duration": "int",
    "cic.flow.bytes_per_sec": "float",
    "cic.flow.packets_per_sec": "float",
    "cic.tcp.syn_count": "int",
    "cic.tcp.ack_count": "int",
    "cic.tcp.fin_count": "int",
    "cic.tcp.rst_count": "int",
    "attack.label": "string",
}


def coerce_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    for col, kind in EXPECTED_COLUMNS.items():
        if col not in df.columns:
            raise ValueError(
                f"Thiếu cột bắt buộc '{col}' trong file dữ liệu. "
                f"Kiểm tra lại bước map CIC-IDS -> ECS."
            )
        if kind == "datetime":
            df[col] = pd.to_datetime(df[col], errors="coerce")
        elif kind == "int":
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int64")
        elif kind == "float":
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype("float64")
        elif kind == "string":
            df[col] = df[col].astype(str)

    # Bỏ các dòng bị lỗi timestamp sau khi coerce (nếu có)
    bad_rows = df["timestamp"].isna().sum()
    if bad_rows:
        print(f"[WARN] Bỏ {bad_rows} dòng có timestamp không hợp lệ.")
        df = df.dropna(subset=["timestamp"])

    # Sắp xếp đúng thứ tự cột như trong EXPECTED_COLUMNS / DDL
    return df[list(EXPECTED_COLUMNS.keys())]


def load_parquet_to_clickhouse(
    file_path: str,
    host: str,
    port: int,
    database: str,
    table: str,
    batch_size: int = 50_000,
) -> None:
    client = clickhouse_connect.get_client(
        host=host,
        port=port,
        database=database,
        username="soc_admin",
        password="soc_pass",
    )

    print(f"Đang đọc file parquet: {file_path}")
    parquet_file = pq.ParquetFile(file_path)
    total_rows_in_file = parquet_file.metadata.num_rows
    print(f"Tổng số bản ghi trong file: {total_rows_in_file:,}")

    total_inserted = 0
    # iter_batches đọc trực tiếp từ disk theo từng batch_size không gây tràn RAM
    for batch_idx, record_batch in enumerate(parquet_file.iter_batches(batch_size=batch_size)):
        chunk = record_batch.to_pandas()
        try:
            chunk = coerce_dtypes(chunk)
        except ValueError as e:
            print(f"[ERROR] Batch {batch_idx}: {e}", file=sys.stderr)
            sys.exit(1)

        client.insert_df(table, chunk)
        total_inserted += len(chunk)
        print(
            f"[OK] Batch {batch_idx}: đã insert {len(chunk):,} dòng "
            f"(tiến độ: {total_inserted:,} / {total_rows_in_file:,})"
        )

    # Verify lại số dòng trong bảng sau khi insert xong
    count_result = client.query(f"SELECT count() FROM {table}")
    print(f"\n Hoàn tất. Tổng số dòng hiện có trong {table}: {count_result.result_rows[0][0]:,}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load parquet (đã map ECS) vào ClickHouse bằng PyArrow")
    parser.add_argument("--csv", default="../../datasets/silver/cicids2017_18cols.parquet", help="Đường dẫn file Parquet")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8123)
    parser.add_argument("--database", default="cic_ids")
    parser.add_argument("--table", default="network_traffic")
    parser.add_argument("--batch-size", type=int, default=50_000)
    args = parser.parse_args()

    load_parquet_to_clickhouse(
        file_path=args.csv,
        host=args.host,
        port=args.port,
        database=args.database,
        table=args.table,
        batch_size=args.batch_size,
    )