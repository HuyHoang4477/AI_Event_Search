"""
Bronze ingest: UNSW-NB15 CSV -> Parquet, dùng DuckDB.

Khớp cấu trúc thư mục thật của dự án:
    datasets/unsw-nb15/bronze/raw/UNSW-NB15_1.csv
    datasets/unsw-nb15/bronze/raw/UNSW-NB15_2.csv
    datasets/unsw-nb15/bronze/raw/UNSW-NB15_3.csv
    datasets/unsw-nb15/bronze/raw/UNSW-NB15_4.csv
    -> datasets/unsw-nb15/bronze/source_system=unsw_nb15/data.parquet

Không transform semantic ở bước này — chỉ ép kiểu thô theo schema cố định
+ gắn metadata nguồn. Semantic mapping (rename field, canonical vocab...)
để dành cho bước Silver.

Lưu ý quan trọng về CSV UNSW-NB15:
- 4 file raw gốc (UNSW-NB15_1..4.csv) trên trang chính chủ THƯỜNG KHÔNG có
  header row.
- Bản "training-set" / "testing-set" (thường thấy trên Kaggle) THÌ CÓ header.
- Script này tự phát hiện header cho từng file (đọc dòng đầu, so với tên cột
  kỳ vọng) nên chạy đúng với cả 2 kiểu, kể cả khi 4 file trộn lẫn kiểu có/không
  header.
- Dùng schema tường minh (không AUTO_DETECT) vì ở scale 2-3 triệu dòng,
  auto-detect trên toàn bộ file tốn thời gian hơn, và có rủi ro suy type khác
  nhau giữa các file nếu 1 file có giá trị NULL/edge-case ở đầu mà file khác
  không có.
"""



# Windows dung cp1252 cho stdout khi ghi ra file, nen moi ky tu tieng Viet deu
# lam script chet voi UnicodeEncodeError — va no CHI chet luc chuyen huong ra
# file, khong chet khi in ra man hinh. Nghia la script chay tot luc thu, hong
# dung luc sinh bao cao.
#
# Tu dat UTF-8 o day thay vi bat nguoi dung nho dat PYTHONIOENCODING.
#
# Khoi nay phai nam SAU `from __future__ import annotations` — cau lenh do bat
# buoc la cau lenh dau tien cua file.
import sys as _sys

for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

import logging
import sys
from pathlib import Path

import duckdb

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("bronze_ingest")


# Schema cố định theo đúng thứ tự 49 cột của các file raw UNSW-NB15.
# Dùng BIGINT/DOUBLE/VARCHAR khớp với kiểu dữ liệu thật đã verify trên file mẫu.
UNSW_COLUMNS = {
    "srcip": "VARCHAR",
    "sport": "BIGINT",
    "dstip": "VARCHAR",
    "dport": "BIGINT",
    "proto": "VARCHAR",
    "state": "VARCHAR",
    "dur": "DOUBLE",
    "sbytes": "BIGINT",
    "dbytes": "BIGINT",
    "sttl": "BIGINT",
    "dttl": "BIGINT",
    "sloss": "BIGINT",
    "dloss": "BIGINT",
    "service": "VARCHAR",
    "sload": "DOUBLE",
    "dload": "DOUBLE",
    "spkts": "BIGINT",
    "dpkts": "BIGINT",
    "swin": "BIGINT",
    "dwin": "BIGINT",
    "stcpb": "BIGINT",
    "dtcpb": "BIGINT",
    "smean": "BIGINT",
    "dmean": "BIGINT",
    "trans_depth": "BIGINT",
    "response_body_len": "BIGINT",
    "ct_srv_src": "BIGINT",
    "ct_state_ttl": "BIGINT",
    "stime": "BIGINT",
    "ltime": "BIGINT",
    "sinpkt": "DOUBLE",
    "dinpkt": "DOUBLE",
    "sjit": "DOUBLE",
    "djit": "DOUBLE",
    "tcprtt": "DOUBLE",
    "synack": "DOUBLE",
    "ackdat": "DOUBLE",
    "ct_dst_ltm": "BIGINT",
    "ct_src_dport_ltm": "BIGINT",
    "ct_dst_sport_ltm": "BIGINT",
    "ct_dst_src_ltm": "BIGINT",
    "is_ftp_login": "BIGINT",
    "ct_ftp_cmd": "BIGINT",
    "ct_flw_http_mthd": "BIGINT",
    "ct_src_ltm": "BIGINT",
    "ct_srv_dst": "BIGINT",
    "is_sm_ips_ports": "BIGINT",
    "attack_cat": "VARCHAR",
    "label": "BIGINT",
}
EXPECTED_FIRST_COL = "srcip"  # dùng để phát hiện có header hay không


def has_header(csv_path: Path) -> bool:
    """
    Đọc dòng đầu tiên của file, so với tên cột kỳ vọng để quyết định có
    header hay không. Xử lý luôn trường hợp file có BOM (id,...).
    """
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        first_line = f.readline().strip()
    first_field = first_line.split(",")[0].strip().lower()
    return first_field == EXPECTED_FIRST_COL


def ingest_unsw_to_bronze(
    con: duckdb.DuckDBPyConnection,
    raw_dir: str,
    source_system: str,
    bronze_root: str,
    file_pattern: str = "UNSW-NB15_*.csv",
) -> int:
    """
    Ingest toàn bộ file CSV khớp pattern trong raw_dir -> 1 Parquet ở Bronze.
    Mỗi file được kiểm tra header riêng (skip=1 nếu có), ép theo UNSW_COLUMNS.
    Trả về tổng số dòng đã ingest.
    """
    files = sorted(Path(raw_dir).glob(file_pattern))
    if not files:
        raise FileNotFoundError(f"Không tìm thấy file nào khớp '{file_pattern}' trong {raw_dir}")

    out_dir = Path(bronze_root) / f"source_system={source_system}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "data.parquet"

    union_parts = []
    for f in files:
        skip_rows = 1 if has_header(f) else 0
        log.info("File %s -> header=%s (skip=%d dòng)", f.name, bool(skip_rows), skip_rows)
        columns_sql = ", ".join(f"'{name}': '{dtype}'" for name, dtype in UNSW_COLUMNS.items())
        union_parts.append(f"""
            SELECT * FROM read_csv(
                '{f.as_posix()}',
                columns = {{{columns_sql}}},
                header = false,
                delim = ',',
                skip = {skip_rows}
            )
        """)

    union_sql = "\nUNION ALL\n".join(union_parts)
    query = f"""
        COPY (
            SELECT
                *,
                '{source_system}'   AS source_system,
                current_timestamp   AS _ingested_at
            FROM ({union_sql})
        ) TO '{out_path}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """
    con.sql(query)

    row_count = con.sql(f"SELECT count(*) FROM read_parquet('{out_path}')").fetchone()[0]
    log.info("Ghi xong %s dòng từ %d file -> %s", row_count, len(files), out_path)
    return row_count


def validate_bronze(con: duckdb.DuckDBPyConnection, parquet_path: str, expected_min_rows: int = 1) -> None:
    """Check tối thiểu trước khi coi Bronze là hợp lệ."""
    row_count = con.sql(f"SELECT count(*) FROM read_parquet('{parquet_path}')").fetchone()[0]
    if row_count < expected_min_rows:
        raise ValueError(f"Bronze validate FAILED: chỉ có {row_count} dòng ở {parquet_path}")

    null_srcip = con.sql(
        f"SELECT count(*) FROM read_parquet('{parquet_path}') WHERE srcip IS NULL"
    ).fetchone()[0]
    if null_srcip > 0:
        raise ValueError(f"Bronze validate FAILED: {null_srcip} dòng có srcip NULL ở {parquet_path}")

    dup_id = con.sql(f"""
        SELECT count(*) FROM (
            SELECT srcip, count(*) c FROM read_parquet('{parquet_path}') GROUP BY srcip HAVING c > 1
        )
    """).fetchone()[0]
    if dup_id > 0:
        log.warning("Có %d id bị trùng lặp giữa các file raw (có thể do overlap giữa UNSW-NB15_1..4.csv)", dup_id)

    log.info("Validate OK: %s dòng, srcip không NULL, %d srcip trùng lặp", row_count, dup_id)


def main() -> None:
    # Sửa lại 3 dòng dưới cho khớp path thật khi chạy trên máy bạn:
    raw_dir = "D:\\AI Event Search\\AI_Event_Search\\datasets\\unsw-nb15\\raw"          # thư mục chứa UNSW-NB15_1..4.csv (hoặc training-set.csv)
    file_pattern = "UNSW-NB15_*.csv"  # đổi thành "UNSW-NB15_*.csv" khi dùng 4 file raw thật
    source_system = "unsw_nb15"
    bronze_root = "D:\\AI Event Search\\AI_Event_Search\\datasets\\unsw-nb15\\bronze"

    con = duckdb.connect()

    try:
        row_count = ingest_unsw_to_bronze(
            con, raw_dir=raw_dir, source_system=source_system,
            bronze_root=bronze_root, file_pattern=file_pattern,
        )
        out_path = f"{bronze_root}/source_system={source_system}/data.parquet"
        validate_bronze(con, out_path, expected_min_rows=1)
        log.info("Bronze ingest THÀNH CÔNG: %s dòng, source_system=%s", row_count, source_system)
    except Exception:
        log.exception("Bronze ingest THẤT BẠI")
        sys.exit(1)
    finally:
        con.close()


if __name__ == "__main__":
    main()