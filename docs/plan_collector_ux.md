# Kế hoạch: Collector thân thiện người dùng, tự thu log

> Mục tiêu: người dùng cài agent **một lần**, sau đó log được gửi về **tự động** (kể cả khi đóng
> cửa sổ, đăng xuất hay khởi động lại máy). Người dùng chỉ vào web để xem.
> Phạm vi: trang `frontend/src/app/collectors/`, `app/api/routes_collectors.py`, thư mục `collector/`.
> Không bao gồm trang Nạp dữ liệu (ingestion).
> Soạn 19/11/2026.

## Hiện trạng trang Collector

1. Chọn nguồn log (Windows Security / Linux SSH).
2. Tự gõ hostname.
3. Tự gõ "tên collector".
4. Bấm "Cấp token & hướng dẫn cài", sao chép token (chỉ hiện một lần).
5. Trên máy đích: cài Git + Python 3.12+, chạy 7–10 lệnh (clone, pip, đặt `AES_URL` bằng IP, đặt token, dry-run, chạy).
6. **Phải giữ cửa sổ Terminal/PowerShell mở**; đóng cửa sổ hoặc tắt máy là agent dừng hẳn.

Hệ quả thấy được: máy `windows-pc` "Mất kết nối" từ 8/11 vì cửa sổ PowerShell đã đóng.

## Các bước

### Bước 1 — Agent chạy nền, tự khởi động cùng máy
- [x] Agent đọc **file cấu hình** (`--config` / `AES_CONFIG`, dạng `KEY=VALUE`); biến môi trường vẫn được ưu tiên.
- [x] Agent ghi log ra file khi chạy nền (`AES_LOG_FILE`, xoay vòng 1 MB × 3).
- [x] Script cài **Linux** `collector/install/install.sh`: tạo user `aes-collector`, cài vào `/opt/aes-collector`
      (venv riêng), ghi `/etc/aes-collector/collector.env` (quyền 640), tự chọn journald hay file log,
      chạy thử một chu kỳ, bật dịch vụ **systemd** tự khởi động. Có `--uninstall`.
- [x] Script cài **Windows** `collector/install/install.ps1`: kiểm tra quyền Admin và Python (chặn Python
      Microsoft Store), cài vào `C:\Program Files\AESCollector` (venv riêng), cấu hình ở
      `C:\ProgramData\AESCollector` (chỉ SYSTEM/Administrators đọc được), chạy thử một chu kỳ, đăng ký
      **Scheduled Task chạy bằng SYSTEM** lúc khởi động máy + tự chạy lại sau 5 phút nếu agent chết. Có `-Uninstall`.
- [x] Trang Collector: hướng dẫn cài đổi sang chạy script cài dịch vụ, nói rõ "đóng cửa sổ vẫn chạy".
- [x] Test: đọc file cấu hình, thứ tự ưu tiên env > file > mặc định.
- [x] Kiểm thử thật trên Windows (19/11/2026): cài xong, chạy thử gửi 438 sự kiện, tác vụ nền gửi heartbeat đều.
- [ ] Kiểm thử thật trên một máy Linux.

### Bước 2 — Cài bằng một lệnh, không cần Git/Python/pip
- [x] Bỏ phụ thuộc `httpx`, dùng `urllib` có sẵn của Python (`collector/transport.py`) → agent không cần `pip install`.
- [x] Server phục vụ `GET /api/collectors/install.ps1`, `/install.sh`, `/agent.zip` (công khai, không chứa bí mật);
      bỏ phụ thuộc vào repo GitHub bên ngoài. Dev: `docker-compose.yml` mount thêm `./collector`.
- [x] Windows: script tự tải Python 3.12.10 bản embeddable (kiểm SHA-256) vào `C:\Program Files\AESCollector\python`.
- [x] Trang web hiện **đúng một lệnh** đã chứa sẵn URL server và token; nút "Sao chép lệnh". Hướng dẫn bỏ bước chép thư mục / cài Python.
- [ ] Chạy lệnh một dòng bằng quyền Admin trên Windows thật (đã thử: tải script, tiếng Việt, báo lỗi không đóng cửa sổ, Python nhúng + agent).
- [ ] Chạy lệnh một dòng bằng sudo trên Linux thật (đã thử: báo lỗi khi thiếu root, tải + chạy agent bằng python3 hệ thống).

### Bước 3 — Form chỉ hỏi một câu
- [x] Form chỉ còn chọn Windows / Linux (chỉ để chọn kiểu lệnh); nguồn log do agent tự chọn theo OS.
- [x] Bỏ ô "tên collector" (tự đặt từ tên máy) — xong 19/11/2026.
- [x] Bỏ ô hostname: agent tự báo tên máy khi đăng ký; ⋯ → Đổi tên (`PATCH /api/collectors/{id}`), cài lại không ghi đè tên.
- [x] Mã cài đặt 24 giờ, tối đa 100 máy, chỉ lưu SHA-256 (bảng `collector_enroll_codes`, migration 008):
      `POST /api/collectors/enroll-codes` (admin) và `POST /api/collectors/enroll` (agent `--enroll`, idempotent theo `machine_id` băm).
      Đã thử với server thật: đăng ký 2 lần cùng máy → 1 collector; mã sai → 401 tiếng Việt.
- [ ] Chạy lệnh có `-Code` bằng PowerShell Admin trên Windows thật.

### Bước 4 — Màn hình "Đang chờ máy kết nối"
- [x] Sau khi hiện lệnh: poll 3 s, hiện ⏳ Chờ máy chạy lệnh → ✅ Đã kết nối → ✅ Đọc được log → ✅ Đã nhận N sự kiện
      (máy gắn với mã đã dùng qua `collectors.enroll_code_id`; agent báo `read_ok` ngay sau chu kỳ đầu, cột `last_read_ok_at`; migration 009).
- [x] Nút "Xem trên Tổng quan" khi đã có sự kiện; 0 sự kiện thì giải thích "chưa có lượt đăng nhập trong 24 giờ".
- [x] Lỗi có mã (`NO_PERMISSION`, `NO_JOURNAL_ACCESS`, `LOG_NOT_FOUND`, `CANNOT_REACH_SERVER`, `PAUSED`...): agent gửi `MÃ: chi tiết`,
      web hiện câu hướng dẫn + "Chi tiết kỹ thuật" (cả trên danh sách máy); cửa sổ lệnh in câu hướng dẫn. Chạy thử lỗi lúc cài cũng đưa lỗi lên web.
      File log chưa từng tồn tại giờ báo `LOG_NOT_FOUND` thay vì im lặng.

### Bước 5 — Danh sách máy dễ hiểu
- [x] Trạng thái bằng câu thường ("Mất kết nối 11 ngày: máy đang tắt, mất mạng hoặc agent đã dừng", "Đang tạm dừng…",
      "Chưa kết nối lần nào") + nút "Cách khắc phục" mở các bước cụ thể.
- [x] ⋯ → Gỡ máy mở hộp thoại: lệnh gỡ agent đúng loại máy (nút Sao chép lệnh) + nút "Gỡ khỏi danh sách".
- [x] Máy đã gỡ ẩn khỏi danh sách, có nút "Hiện N máy đã gỡ".

### Bước 6 — Làm sau (hoãn theo quyết định 19/11/2026)
- [ ] Đóng gói `.exe`/`.msi` có ký số, cài bằng double-click.
- [ ] Agent tự cập nhật phiên bản.
- [ ] Email cảnh báo khi máy im lặng quá X giờ.

## Nhật ký thực hiện
- 19/11/2026 (6): xong code Bước 5 (chỉ frontend). Trang biên dịch được trên frontend dev; chưa xem trên trình duyệt.
- 19/11/2026 (5): xong code Bước 4. Thử với server thật: đăng ký → chạy thử log rỗng → "đọc được, 0 sự kiện";
  file log sai đường dẫn → `LOG_NOT_FOUND` lên server. 44 test collector pass. Chưa xem màn hình chờ trên trình duyệt.
- 19/11/2026 (4): xong code Bước 3. Lệnh cài dùng `-Code` / `--code` thay `-Token`; menu ⋯ còn Tạm dừng, Đổi tên, Gỡ máy
  (bỏ "Tạo lệnh cài mới" vì chạy lại lệnh cài là nhận lại máy cũ). 39 test collector pass.
- 19/11/2026 (3): xong code Bước 2. Lệnh Windows: `& ([scriptblock]::Create((irm "<server>/api/collectors/install.ps1"))) -Url ... -Token ...`;
  Linux: `curl -fsSL <server>/api/collectors/install.sh | sudo bash -s -- --url ... --token ...`. Agent 0.3.0. 30 test pass.
- 19/11/2026 (2): làm gọn trang Collector — chọn Windows/Linux bằng 2 thẻ, một ô tên máy, chỉ hiện một lệnh
  cho đúng OS kèm nút Sao chép lệnh; hướng dẫn từng bước + câu hỏi thường gặp chuyển vào nút "Hướng dẫn sử dụng";
  danh sách máy hiện "x sự kiện · cập nhật y phút trước", thao tác gom vào menu ⋯ (Tạm dừng, Tạo lệnh cài mới, Gỡ máy).
  Agent tắt log INFO của httpx.
- 19/11/2026: xong phần code Bước 1. Đã kiểm: test agent + API collector (25 pass), chạy thử
  agent bằng `--config` (dry-run, ghi log file), `bash -n` cho `install.sh`, parse JSX trang Collector.
  **Chưa kiểm:** chạy `install.sh` thật (cần root + systemd) và `install.ps1` (cần máy Windows).
  Trang Collector bỏ link repo GitHub bên ngoài; hướng dẫn tạm là chép thư mục `collector/`
  của dự án sang máy đích, cho tới khi Bước 2 cho server tự phát agent.
