# Network logs mẫu để thử AES ML Shadow

File `pfsense_firewall_2026-12-05.log` có 150 dòng pfSense giả lập:

- 60 kết nối TCP bị chặn, mô phỏng một máy dò nhiều cổng.
- 60 kết nối HTTPS được cho phép.
- 30 truy vấn DNS được cho phép.

Các địa chỉ IP thuộc dải dành riêng cho tài liệu ví dụ (TEST-NET), không phải địa chỉ máy thật. Đây là dữ liệu tổng hợp để kiểm tra ingest và luồng shadow; **không dùng để đánh giá độ chính xác của model**.

## Nạp qua giao diện

1. Vào **Nạp dữ liệu** và tải file `.log` lên.
2. Đặt mã nguồn là `pfsense_fw`, dùng mapping pfSense hiện có.
3. Xem preview/chất lượng rồi mới xác nhận nạp vào tenant `acme`.

Mapping tương ứng: `mappings/sources/pfsense_fw.yaml`. Bản kiểm tra dry-run bằng mapping này đã bóc đủ 150/150 dòng và đạt các kiểm tra parse, timestamp, source IP, destination port.

## Chạy ML Shadow sau khi nạp

```powershell
$env:ML_SHADOW_ENABLED = "true"
uv run --group ml python scripts/run_ml_shadow.py --tenant acme --source-system pfsense_fw --from 2026-12-05T01:00:00Z --to 2026-12-05T01:04:00Z --limit 1000
```

Kết quả chỉ ghi vào bảng shadow và hiện trên Dashboard; không tạo alert. Tắt flag sau khi thử bằng `$env:ML_SHADOW_ENABLED = "false"`.
