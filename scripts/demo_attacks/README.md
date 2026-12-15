# Bộ kịch bản demo phát hiện tấn công AES

Các sự kiện do script tạo là **dữ liệu tổng hợp**, không kết nối tới máy/IP thật. Mặc định script chỉ tạo file log. Cờ `--ingest` mới append sự kiện vào ClickHouse qua mapping và pipeline nạp dữ liệu của AES; script không xoá/thay partition.

## Chạy demo tổng hợp

Từ thư mục gốc repo:

```powershell
uv run --group ml python scripts/demo_attacks/demo_attack_scenarios.py
```

Tạo bốn log trong `samples/demo_attacks/generated/`:

| Domain | Nguồn AES | Kịch bản |
|---|---|---|
| Linux authentication | `sshd_auth` | 22 lần SSH password thất bại + 1 lần `Accepted password` từ một IP trong ~46 giây (kích hoạt cả T1110 & T1078) |
| Windows authentication | `winsec_logon` | 22 sự kiện 4625 từ một IP trong khoảng 42 giây |
| Network | `pfsense_fw` | 60 flow bị chặn, 60 cổng đích khác nhau trong một cửa sổ 60 giây (T1046) |
| Web | `apache_access` | 55 đường dẫn riêng biệt trả HTTP 404 |

IP đều thuộc các dải dành cho ví dụ tài liệu (`203.0.113.0/24`, `198.51.100.0/24`, `192.0.2.0/24`). Chạy demo không phát traffic mạng.

## Nạp vào AES và chấm điểm đủ 3 kỹ thuật ML (`T1046`, `T1110`, `T1078`)

```powershell
uv run --group ml python scripts/demo_attacks/demo_attack_scenarios.py --tenant acme --ingest --score-ml
```

*(Cờ cũ `--score-network-ml` vẫn được giữ làm bí danh tương thích của `--score-ml`.)*

Lệnh này nạp sự kiện qua các mapping đang dùng (`sshd_auth`, `winsec_logon`, `pfsense_fw`, `apache_access`) và chạy bộ chấm điểm MITRE ML từ `notebooks/split/` (`T1046/XGBoost`, `T1110/XGBoost`, `T1078/RandomForest`) với đầy đủ guardrail chống báo động giả (`T1046: conn>=5`, `T1110: fails>=3`, `T1078: success>=1`).

Nếu muốn tách bước chấm ML ra khỏi ingest:

```powershell
$env:ML_SHADOW_ENABLED = "true"
uv run --group ml python scripts/run_ml_shadow.py --tenant acme --techniques T1046,T1110,T1078 --from <UTC-bat-dau> --to <UTC-ket-thuc> --limit 1000
```

## Xem kết quả

- **Tổng quan → Dấu hiệu tấn công:** kiểm tra các SQL probe tĩnh cho `T1110`, `T1078`, `T1046`.
- **Tổng quan → Phát hiện ML (MITRE ATT&CK):** xem 3 thẻ `T1046`, `T1110`, `T1078`, đổi trực tiếp giữa 3 chế độ **Shadow / Advisory / Hybrid** (admin), bấm **Chấm điểm ML** hoặc bấm **Điều tra** trên top IP đáng ngờ để mở thẳng sang `/search`.
