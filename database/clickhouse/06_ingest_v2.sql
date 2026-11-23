-- Nâng cấp module nạp dữ liệu v2 (docs/plan_ingestion_v2.md).
--
-- 01_schema.sql dùng CREATE TABLE IF NOT EXISTS nên KHÔNG thêm cột vào bảng đã
-- có. File này thêm cột cho cơ sở dữ liệu đang chạy; chạy lại nhiều lần vô hại.
-- Phải chạy TRƯỚC khi triển khai code mới: pipeline chèn theo danh sách cột
-- sinh từ schema.py, thiếu cột là lệnh INSERT hỏng.

-- IP dạng chữ, giữ được cả IPv6 (source_ip/destination_ip chỉ nhận IPv4).
ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS source_address String DEFAULT '' CODEC(ZSTD(1))
        AFTER destination_ip;

ALTER TABLE soc.soc_unified_events
    ADD COLUMN IF NOT EXISTS destination_address String DEFAULT '' CODEC(ZSTD(1))
        AFTER source_address;

-- Lấp cho dữ liệu cũ từ cột IP (chạy nền, không khoá bảng). toString +
-- bỏ ::ffff: đúng cả khi cột là IPv4 (trước B12) lẫn IPv6 (sau B12, CSDL mới).
ALTER TABLE soc.soc_unified_events
    UPDATE source_address = replaceRegexpOne(toString(assumeNotNull(source_ip)), '^::ffff:', '')
    WHERE source_address = '' AND source_ip IS NOT NULL;

ALTER TABLE soc.soc_unified_events
    UPDATE destination_address = replaceRegexpOne(toString(assumeNotNull(destination_ip)), '^::ffff:', '')
    WHERE destination_address = '' AND destination_ip IS NOT NULL;
