"""Filter Bronze parquet data to the 18-column ECS/custom schema."""


from __future__ import annotations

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

import argparse
from pathlib import Path
import duckdb


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "Data" / "Bronze" / "*.parquet"
DEFAULT_OUTPUT = PROJECT_ROOT / "Data" / "Silver" / "cicids2017_18cols.parquet"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="Parquet file, directory, or glob pattern (default: Data/Bronze/*.parquet).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output parquet path (default: Data/Silver/cicids2017_18cols.parquet).",
    )
    return parser


def input_glob(input_path: Path) -> str:
    path_text = str(input_path)
    if any(character in path_text for character in "*?["):
        return path_text
    if input_path.is_dir():
        return str(input_path / "*.parquet")
    return path_text


def sql_literal(path: Path | str) -> str:
    return str(path).replace("'", "''")


def filter_parquet(input_path: Path, output_path: Path) -> tuple[int, int]:
    parquet_glob = input_glob(input_path)
    if not any(character in parquet_glob for character in "*?[") and not Path(parquet_glob).exists():
        raise FileNotFoundError(f"Input parquet not found: {input_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    input_literal = sql_literal(parquet_glob)
    output_literal = sql_literal(output_path.resolve())

    query = f"""
        COPY (
            SELECT
                coalesce(
                    try_strptime(trim("Timestamp"), '%m/%d/%Y %H:%M:%S'),
                    try_strptime(trim("Timestamp"), '%m/%d/%Y %H:%M')
                ) AS timestamp,
                trim("Source IP") AS "source.ip",
                try_cast("Source Port" AS USMALLINT) AS "source.port",
                try_cast("Total Fwd Packets" AS UBIGINT) AS "source.packets",
                try_cast("Total Length of Fwd Packets" AS DOUBLE) AS "source.bytes",
                trim("Destination IP") AS "destination.ip",
                try_cast("Destination Port" AS USMALLINT) AS "destination.port",
                try_cast("Total Backward Packets" AS UBIGINT) AS "destination.packets",
                try_cast("Total Length of Bwd Packets" AS DOUBLE) AS "destination.bytes",
                trim(CAST("Protocol" AS VARCHAR)) AS "network.transport",
                try_cast("Flow Duration" AS UBIGINT) AS "event.duration",
                try_cast("Flow Bytes/s" AS DOUBLE) AS "cic.flow.bytes_per_sec",
                try_cast("Flow Packets/s" AS DOUBLE) AS "cic.flow.packets_per_sec",
                try_cast("SYN Flag Count" AS UBIGINT) AS "cic.tcp.syn_count",
                try_cast("ACK Flag Count" AS UBIGINT) AS "cic.tcp.ack_count",
                try_cast("FIN Flag Count" AS UBIGINT) AS "cic.tcp.fin_count",
                try_cast("RST Flag Count" AS UBIGINT) AS "cic.tcp.rst_count",
                trim("Label") AS "attack.label"
            FROM read_parquet('{input_literal}', union_by_name = true)
        ) TO '{output_literal}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """

    with duckdb.connect() as connection:
        connection.execute(query)
        row_count = connection.execute(
            f"SELECT count(*) FROM read_parquet('{output_literal}')"
        ).fetchone()[0]
        column_count = len(connection.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{output_literal}')"
        ).fetchall())
    return row_count, column_count


def main() -> None:
    args = build_parser().parse_args()
    row_count, column_count = filter_parquet(args.input, args.output)
    print(f"Wrote {row_count:,} rows and {column_count} columns to {args.output}")


if __name__ == "__main__":
    main()