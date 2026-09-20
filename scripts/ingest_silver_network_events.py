"""Build Silver unified events and source-specific flattened events.

The unified parquet is the stable contract between source normalization and
downstream consumers. Source-specific attributes stay in JSON until a
dedicated flattened model is needed.
"""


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
import logging
from pathlib import Path

import duckdb


LOG = logging.getLogger("silver_events")


UNSW_COLUMNS = (
	"srcip, sport, dstip, dport, proto, state, dur, sbytes, dbytes, "
	"sttl, dttl, sloss, dloss, service, sload, dload, spkts, dpkts, "
	"swin, dwin, stcpb, dtcpb, smean, dmean, trans_depth, "
	"response_body_len, ct_srv_src, ct_state_ttl, stime, ltime, "
	"sinpkt, dinpkt, sjit, djit, tcprtt, synack, ackdat, ct_dst_ltm, "
	"ct_src_dport_ltm, ct_dst_sport_ltm, ct_dst_src_ltm, is_ftp_login, "
	"ct_ftp_cmd, ct_flw_http_mthd, ct_src_ltm, ct_srv_dst, "
	"is_sm_ips_ports, attack_cat, label"
)


def sql_path(path: Path) -> str:
	"""Return a DuckDB-safe path literal."""
	return str(path).replace("\\", "/").replace("'", "''")


def unsw_queries(silver_path: Path, source_system: str) -> tuple[str, str]:
	source = sql_path(silver_path)
	source_literal = source_system.replace("'", "''")
	relation = f"read_parquet('{source}')"

	# UNSW has no real event timestamp or source id. The persisted source row
	# number gives duplicate-valued rows distinct IDs without inventing time.
	event_id = f"md5(concat('{source_literal}:', CAST(_source_row_number AS VARCHAR)))"
	attributes = (
		"to_json(struct_pack("
		"network_transport := lower(network_protocol), "
		"network_service := network_service, "
		"network_connection_state := upper(connection_state), "
		"network_duration := network_duration, "
		"source_bytes := source_bytes, "
		"destination_bytes := destination_bytes, "
		"source_packets := source_packets, "
		"destination_packets := destination_packets, "
		"source_ttl := source_ttl, "
		"destination_ttl := destination_ttl, "
		"source_packet_loss := source_packet_loss, "
		"destination_packet_loss := destination_packet_loss, "
		"source_load := source_load, "
		"destination_load := destination_load, "
		"source_port := source_port, "
		"destination_port := destination_port"
		"))"
	)
	metadata = (
		"to_json(struct_pack(source_system := '"
		f"{source_literal}', ingested_at := _ingested_at))"
	)

	unified = f"""
		SELECT
			{event_id} AS event_id,
			'{source_literal}' AS source_system,
			'network' AS event_category,
			'network_flow' AS event_kind,
			CAST(NULL AS TIMESTAMP) AS event_timestamp,
			(attack_label = 1) AS ground_truth_is_attack,
			attack_category AS ground_truth_attack_category,
			{attributes} AS event_attributes,
			{metadata} AS source_metadata
		FROM {relation}
	"""

	network = f"""
		SELECT
			{event_id} AS event_id,
			'{source_literal}' AS source_system,
			lower(network_protocol) AS network_transport,
			network_service,
			upper(connection_state) AS network_connection_state,
			source_ip,
			destination_ip,
			source_port,
			destination_port,
			network_duration,
			source_packets,
			destination_packets,
			source_bytes,
			destination_bytes,
			source_ttl,
			destination_ttl,
			source_load,
			destination_load,
			source_packet_loss,
			destination_packet_loss,
			source_inter_packet_time,
			destination_inter_packet_time,
			source_jitter,
			destination_jitter,
			source_tcp_window,
			destination_tcp_window,
			source_tcp_base_sequence,
			destination_tcp_base_sequence,
			tcp_round_trip_time,
			syn_ack_time,
			ack_data_time,
			source_packet_size_mean,
			destination_packet_size_mean,
			transaction_depth,
			response_body_length,
			context_service_source_count,
			context_state_ttl_count,
			context_destination_ltm_count,
			context_source_destination_port_count,
			context_destination_source_port_count,
			context_destination_source_ltm_count,
			ftp_login_indicator,
			ftp_command_count,
			http_method_flow_count,
			context_source_ltm_count,
			context_service_destination_count,
			same_src_dst_ip_port_indicator,
			attack_category AS ground_truth_attack_category,
			(attack_label = 1) AS ground_truth_is_attack,
			_ingested_at
		FROM {relation}
	"""
	return unified, network


def write_parquet(con: duckdb.DuckDBPyConnection, query: str, output: Path) -> int:
	output.parent.mkdir(parents=True, exist_ok=True)
	con.execute(
		f"COPY ({query}) TO '{sql_path(output)}' "
		"(FORMAT PARQUET, COMPRESSION ZSTD, OVERWRITE_OR_IGNORE TRUE)"
	)
	return con.execute(f"SELECT count(*) FROM read_parquet('{sql_path(output)}')").fetchone()[0]


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__)
	root = Path(__file__).resolve().parents[1]
	parser.add_argument(
		"--silver-input",
		type=Path,
		default=root / "datasets/unsw-nb15/silver/source_system=unsw_nb15/data.parquet",
		help="Source-specific Silver parquet (currently UNSW-NB15).",
	)
	parser.add_argument("--source-system", default="unsw_nb15")
	parser.add_argument(
		"--output-root",
		type=Path,
		default=root / "datasets/silver",
		help="Root directory for unified_events and flattened models.",
	)
	args = parser.parse_args()

	if not args.silver_input.is_file():
		raise FileNotFoundError(f"Silver input not found: {args.silver_input}")

	logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
	con = duckdb.connect()
	try:
		unified_query, network_query = unsw_queries(args.silver_input, args.source_system)
		unified_path = args.output_root / "unified_events" / f"source_system={args.source_system}" / "data.parquet"
		network_path = args.output_root / "network_events" / f"source_system={args.source_system}" / "data.parquet"
		unified_count = write_parquet(con, unified_query, unified_path)
		network_count = write_parquet(con, network_query, network_path)
		LOG.info("Unified Silver: %s rows -> %s", unified_count, unified_path)
		LOG.info("Network Silver: %s rows -> %s", network_count, network_path)
	finally:
		con.close()


if __name__ == "__main__":
	main()
