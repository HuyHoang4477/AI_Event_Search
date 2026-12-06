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
| Linux authentication | `sshd_auth` | 22 lần SSH password thất bại từ một IP trong khoảng 42 giây |
| Windows authentication | `winsec_logon` | 22 sự kiện 4625 từ một IP trong khoảng 42 giây |
| Network | `pfsense_fw` | 60 flow bị chặn, 60 cổng đích khác nhau trong một cửa sổ 30 giây |
| Web | `apache_access` | 55 đường dẫn riêng biệt trả HTTP 404 |

IP đều thuộc các dải dành cho ví dụ tài liệu (`203.0.113.0/24`, `198.51.100.0/24`, `192.0.2.0/24`). Chạy demo không phát traffic mạng.

## Nạp vào AES và thử rule + ML

```powershell
uv run --group ml python scripts/demo_attacks/demo_attack_scenarios.py --tenant acme --ingest --score-network-ml
```

Lệnh này thêm sự kiện qua các mapping đang dùng (`sshd_auth`, `winsec_logon`, `pfsense_fw`, `apache_access`) và sau đó gọi Network scorer với `ML_SHADOW_ENABLED=true` chỉ cho tiến trình đó. Kết quả ML chỉ được ghi ở bảng shadow; **không tạo alert**. Các ID/tên test có nonce để có thể chạy lại mà tránh trùng event.

Nếu muốn tách bước chấm ML ra khỏi ingest:

```powershell
$env:ML_SHADOW_ENABLED = "true"
uv run --group ml python scripts/run_ml_shadow.py --tenant acme --source-system pfsense_fw --from <UTC-bat-dau> --to <UTC-ket-thuc> --limit 1000
$env:ML_SHADOW_ENABLED = "false"
```

Lấy khoảng thời gian từ timestamp đầu/cuối trong file `*_network.log`; dùng ISO-8601 UTC. Thời lượng tối thiểu nên bao trùm cửa sổ scan 30 giây.

## Xem kết quả

- **Tổng quan → Dấu hiệu tấn công:** kiểm tra `T1110` cho SSH/Windows và `T1046` cho network/web. Rule `T1110` cần ít nhất 20 lần thất bại trong 10 phút; nhánh password spraying cần ít nhất 5 lỗi, từ 3 user và tối thiểu một nửa lỗi là user không tồn tại. Web path scan cần ít nhất 50 path riêng, tối thiểu 10 event và tỷ lệ 404 từ 70%.
- **ML Shadow:** tìm model `LightGBM · v2.1.0-shadow` và batch vừa chấm. Network demo tạo 60 flow trong một cặp IP/cửa sổ 30 giây, đúng domain/feature family mà scorer hiện tại đọc.

Model hiện được đánh dấu `experimental_shadow_only`; holdout theo dataset chưa qua cổng FPR (FPR gộp khoảng 4,09%, một fold tới 13,18%). Vì vậy điểm có thể dưới ngưỡng `0.95` và `would_alert=0`. Đó vẫn là kết quả demo hợp lệ: nó chứng minh đường scoring chạy, nhưng **không chứng minh độ chính xác** hay sẵn sàng bật alert.

## Phạm vi

Repo hiện có mapping phù hợp cho authentication, network firewall flow và Apache web access. Script chưa sinh domain process, cloud, DNS hoặc endpoint telemetry vì chưa có ingest mapping/runtime tương ứng trong bộ mapping hiện hành. Kịch bản SSH ở đây là log mô phỏng để thử AES end-to-end; nó không brute-force daemon SSH thật.
