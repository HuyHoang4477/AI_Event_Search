-- Silver normalization template for UNSW-NB15.
-- The runner replaces these placeholders before executing this file:
--   {{BRONZE_PATH}}
--   {{SILVER_PATH}}
-- Edit the SELECT list below to change the canonical field names and casts.

COPY (
    SELECT
        -- Network identity
        srcip AS source_ip,
        sport AS source_port,
        dstip AS destination_ip,
        dport AS destination_port,
        proto AS network_protocol,
        state AS connection_state,
        service AS network_service,

        -- Flow metrics
        try_cast(dur AS DOUBLE) AS network_duration,
        try_cast(sbytes AS BIGINT) AS source_bytes,
        try_cast(dbytes AS BIGINT) AS destination_bytes,
        try_cast(spkts AS BIGINT) AS source_packets,
        try_cast(dpkts AS BIGINT) AS destination_packets,

        -- Dataset labels
        attack_cat AS attack_category,
        try_cast(label AS INTEGER) AS attack_label,

        -- Keep provenance and a stable row identity for downstream event IDs
        _source_row_number,
        source_system,
        _ingested_at,

        -- TODO: add more normalized fields here.
        -- Example:
        try_cast(sttl AS INTEGER) AS source_ttl,
        try_cast(dttl AS INTEGER) AS destination_ttl,
        try_cast(sloss AS INTEGER) AS source_packet_loss,
        try_cast(dloss AS INTEGER) AS destination_packet_loss,
        try_cast(sload AS INTEGER) AS source_load,
        try_cast(dload AS INTEGER) AS destination_load,
        try_cast(swin AS INTEGER) AS source_tcp_window,
        try_cast(dwin AS INTEGER) AS destination_tcp_window,
        try_cast(smean AS INTEGER) AS source_packet_size_mean,
        try_cast(dmean AS INTEGER) AS destination_packet_size_mean,
        try_cast(stcpb AS INTEGER) AS source_tcp_base_sequence,
        try_cast(dtcpb AS INTEGER) AS destination_tcp_base_sequence,
        try_cast(trans_depth AS INTEGER) AS transaction_depth,
        try_cast(response_body_len AS INTEGER) AS response_body_length,
        try_cast(sjit AS INTEGER) AS source_jitter,
        try_cast(djit AS INTEGER) AS destination_jitter,
        try_cast(stime AS DOUBLE) AS record_start_time,
        try_cast(ltime AS DOUBLE) AS record_last_time,
        try_cast(sinpkt AS DOUBLE) AS source_inter_packet_time,
        try_cast(dinpkt AS DOUBLE) AS destination_inter_packet_time,
        try_cast(tcprtt AS DOUBLE) AS tcp_round_trip_time,
        try_cast(synack AS DOUBLE) AS syn_ack_time,
        try_cast(ackdat AS DOUBLE) AS ack_data_time,
        try_cast(is_sm_ips_ports AS INTEGER) AS same_src_dst_ip_port_indicator,
        try_cast(ct_state_ttl AS INTEGER) AS context_state_ttl_count,
        try_cast(ct_flw_http_mthd AS INTEGER) AS http_method_flow_count,
        try_cast(is_ftp_login AS INTEGER) AS ftp_login_indicator,
        try_cast(ct_ftp_cmd AS INTEGER) AS ftp_command_count,
        try_cast(ct_srv_src AS INTEGER) AS context_service_source_count,
        try_cast(ct_srv_dst AS INTEGER) AS context_service_destination_count,
        try_cast(ct_dst_ltm AS INTEGER) AS context_destination_ltm_count,
        try_cast(ct_src_ltm AS INTEGER) AS context_source_ltm_count,
        try_cast(ct_src_dport_ltm AS INTEGER) AS context_source_destination_port_count,
        try_cast(ct_dst_sport_ltm AS INTEGER) AS context_destination_source_port_count,
        try_cast(ct_dst_src_ltm AS INTEGER) AS context_destination_source_ltm_count

    FROM (
        SELECT
            *,
            row_number() OVER () AS _source_row_number
        FROM read_parquet('{{BRONZE_PATH}}')
    )
) TO '{{SILVER_PATH}}'
(FORMAT PARQUET, COMPRESSION ZSTD, OVERWRITE_OR_IGNORE TRUE);

-- Cheap post-write check. DuckDB CLI prints this result after the COPY.
SELECT count(*) AS normalized_rows
FROM read_parquet('{{SILVER_PATH}}');
