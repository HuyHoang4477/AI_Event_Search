# Kế hoạch: nâng cấp usecase "Nạp file" (ingestion)

> Mục tiêu: người không biết YAML/regex vẫn nạp được log của mình trong vài
> phút, và không mất dữ liệu ngoài ý muốn. Cập nhật 07/11/2026.

## Hiện trạng (đã thử thực tế bằng code, 14 loại file mẫu)

| Loại file | Trước khi làm |
|---|---|
| JSONL / JSON array, syslog BSD, Apache, pfSense (syslog + key=value) | ✅ chạy |
| CSV / TSV | ❌ chạy thử báo `parse_line không dùng được cho format 'csv'` |
| CSV có ngoặc kép, dấu `;`, BOM UTF-8 | ❌ / ⚠️ |
| Zeek `conn.log` (TSV có `#fields`) | ❌ |
| CEF, Windows Event XML | ❌ không có mẫu |
| File UTF-16, `.gz`, `.zip` | ❌ (chỉ đọc UTF-8) |
| Nạp lại cùng nguồn | ⚠️ xoá cả phân vùng THÁNG của nguồn đó, không cảnh báo |

## Các task (làm lần lượt, mỗi task có test và kiểm lại trước khi sang task sau)

| # | Task | Tiêu chí xong |
|---|---|---|
| T1 | CSV/TSV/Zeek chạy đầu-cuối | dò đúng dấu phân cách, bỏ BOM, ngoặc kép, `#fields` của Zeek; chạy thử + nạp ra đủ dòng; dòng sai số cột vào danh sách "không bóc được", không mất im lặng |
| T2 | Encoding tự dò + `.gz`/`.zip` | UTF-16/BOM/Windows-125x đọc đúng tiếng Việt; giải nén tự động; có giới hạn kích thước sau giải nén (chống zip bomb) |
| T3 | An toàn khi nạp lại | cảnh báo trước khi ghi đè ("sẽ thay N sự kiện của tháng M"); chế độ nạp thêm (append) không xoá phân vùng |
| T4 | CEF/LEEF và Windows Event XML | có mẫu dựng sẵn, dò tự động, ánh xạ ra cột chuẩn |
| T5 | Sau khi nạp | gợi ý câu hỏi phù hợp nguồn vừa nạp; file mẫu tải về từ giao diện |

Ngoài phạm vi (ghi lại để khỏi quên): nhận diện loại log theo chữ ký
(Fortigate, Palo Alto, Cisco, CloudTrail…), AI đề xuất regex cho log lạ, upload
theo luồng cho file lớn, chọn múi giờ log, nạp liên tục qua Collector từ quy tắc
đã duyệt.

## Nguyên tắc giữ nguyên
- Bộ máy ánh xạ **không bao giờ gọi AI** lúc nạp; log thô không rời hệ thống.
- Dòng không bóc được phải được giữ lại để soi, không vứt im lặng.
- Quy tắc ánh xạ là dữ liệu có cấu trúc, không `eval`.

## Nhật ký thực hiện
(điền sau mỗi task)

### T1 — xong (07/11/2026)
- `engine.read_delimited/run_delimited` dùng module `csv` thật: ngoặc kép, BOM, số cột sai → vào danh sách "không bóc được" (không mất im lặng); Zeek `#fields` (tab hoặc dấu cách), `-`/`(empty)` = rỗng.
- `detect`: tự đoán dấu `, ; TAB |` (>= 60% dòng cùng số cột); log text quen thuộc (syslog/Apache/pfSense) và CEF/LEEF KHÔNG bị nhận nhầm thành CSV; epoch có phần thập phân.
- Bỏ gợi ý `uid → user_name` (Zeek `uid` là mã kết nối).
- Test: `tests/test_ingest_delimited.py` (10). Chạy thử thật với `zeek/conn.log` qua `pipeline.ingest(dry_run)`: 3/3 dòng, kiểm chất lượng đạt.
- Toàn bộ: 190+ đạt; 4 test hỏng có sẵn (đăng nhập), không đổi.

### T2 — xong (07/11/2026)
- `app/data/upload.py`: tự nhận UTF-8/BOM/UTF-16 (có và không BOM)/cp1258/cp1252; giải nén `.gz` và `.zip` (zip nhiều file → dùng file đầu và báo); giới hạn 100 MB sau giải nén (chống zip bomb, kiểm cả kích thước khai báo lẫn lúc đọc thật); file nhị phân (`.evtx`, `.xlsx`) → lỗi rõ ràng.
- `/api/ingest/analyze` trả thêm `encoding`, `compression`, `inner_name`, `notes`; giao diện hiện chúng.
- Test: `tests/test_upload_decode.py` (7) + chạy thật qua TestClient `POST /api/ingest/analyze` với csv UTF-16, `.gz`, `.zip`, nhị phân: đúng như kỳ vọng.
- Lưu ý đã biết: cp1258 không có dấu `^` tổ hợp nên chỉ đọc đúng log cp1258 thật (dấu mũ dựng sẵn); cp1252 là phương án cuối nên có thể đoán sai — encoding đã đoán được hiện ra để người dùng nhận biết.

### T3 — code xong, CHƯA kiểm thử với ClickHouse thật (07/11/2026)
- `pipeline.month_impact`: đếm theo THÁNG số sự kiện mới và số đang có của cùng nguồn. `pipeline.ingest(skip_existing=True, replace_partitions=False)`: chế độ thêm vào bỏ sự kiện đã có (cùng `event_id` băm từ nội dung) TRƯỚC khi chèn, nên bảng đếm sẵn (MV) không cộng dồn.
- API: `POST /api/ingest/impact` (đọc cả file, không ghi), `POST /api/ingest/commit` nhận `mode=replace|append` (mặc định giữ nguyên `replace`).
- Giao diện: sau "Chạy thử đạt" hiện khung cảnh báo theo tháng + chọn Thêm vào / Thay thế; mặc định "Thêm vào" khi nguồn đã có dữ liệu cùng tháng; hiện rõ "Sẽ mất N sự kiện".
- Test: `tests/test_ingest_modes.py` (5, ClickHouse giả). **Còn nợ:** chạy kịch bản thật (nạp ngày 1 → impact → append → nạp lại → replace → dọn) khi Docker bật lại: `scratchpad/ing/e2e_t3.py`.
- Ghi nhận: Collector đã dùng append từ trước nhưng chưa dedupe khi gửi lại lô; có thể bật `skip_existing=True` ở `routes_collectors` (chưa làm).

### T4 — xong (07/11/2026)
- **CEF** (có/không header syslog, thoát nghĩa `\=`, giá trị chứa dấu cách), **LEEF 1.0** (tách bằng TAB), **Windows Event XML** (nhiều dòng, nhiều `<Event>`, mẫu bị cắt giữa chừng chỉ mất sự kiện cuối, từ chối DOCTYPE/ENTITY).
- Hạ tầng: `ParseSpec.kv_fields/kv_sep` + `engine.expand_kv` (bung `khoá=giá trị` thành trường riêng), `format: xml` + `engine.xml_records/run_xml`.
- Dò & nháp: mẫu `cef`/`leef` đứng đầu danh sách (log syslog bọc CEF cũng khớp syslog_bsd); khi nhiều trường cùng đoán ra một cột thì chọn trường **điền nhiều nhất** (trước đây chọn trường đầu tiên → có thể làm cả cột rỗng); gợi ý sẵn luật `event_outcome/event_action` cho EventID 4624/4625/4634.
- Test: `tests/test_ingest_cef_xml.py` (9). Kiểm qua API thật `POST /api/ingest/analyze` + `/dry-run` với CEF, LEEF, XML: 2/2 dòng, kiểm chất lượng đạt.
- Hạn chế đã biết: không bỏ thoát nghĩa `\|` ở phần header CEF; LEEF 2.0 (có ký tự phân cách tuỳ chọn) chưa hỗ trợ; `duser/shost/dhost` chưa được đoán cột (mơ hồ nguồn/đích).

### T5 — xong, trừ phần chạy thật với ClickHouse (07/11/2026)
- File mẫu tải ngay trên giao diện: `GET /api/ingest/samples` + `/samples/{key}` (danh sách CỐ ĐỊNH 8 file, không nhận đường dẫn → không path traversal). Thêm 4 file mẫu mới ở `datasets/raw/_samples/` (CSV đăng nhập, CEF, LEEF, Windows XML).
- Gợi ý câu hỏi sau khi nạp: `app/data/suggest.py` (tất định, theo cột/loại sự kiện của quy tắc), trả trong `POST /ingest/commit` → giao diện hiện các nút → mở `/search?q=…&source=…` (chỉ điền sẵn, không tự gửi; `source` được kiểm định dạng ở FE và đối chiếu với nguồn của khách hàng ở máy chủ).
- **Lỗi thật tìm ra nhờ test file mẫu:** YAML nháp tự sinh cho Apache/sshd bị chặn bởi `event_id_unique` (nhiều request cùng giây/IP trùng mã) → người dùng không nạp được log Apache qua giao diện. Sửa: nháp thêm `message` vào `event_id.fields`; engine đánh số lần xuất hiện thứ n của sự kiện giống hệt (mã vẫn duy nhất và TẤT ĐỊNH, nên chế độ "thêm vào" vẫn nhận ra sự kiện đã có).
- Test: `tests/test_ingest_samples.py` (13): mỗi file mẫu đi hết Phân tích → Chạy thử qua API thật, đạt >= 95%.

## Tổng kết (07/11/2026)
Test: 225 đạt, 4 hỏng có sẵn (đăng nhập/phạm vi kỹ thuật), không do các thay đổi này.

### Còn nợ
1. **Chạy thật với ClickHouse** (Docker Desktop đang tắt lúc làm): kịch bản T3 `scratchpad/ing/e2e_t3.py` (nạp ngày 1 → impact → append → nạp lại → replace → dọn); nạp thử một file mẫu bằng giao diện.
2. `next build` chưa chạy được vì `frontend/.next` thuộc sở hữu root (do container); đã kiểm cú pháp JSX bằng SWC cho 3 file đã sửa. Xoá `.next` rồi build lại.
3. Collector: bật `skip_existing=True` ở `routes_collectors` để gửi lại lô không nhân đôi (chưa làm).
4. Ngoài phạm vi, chưa làm: nhận diện loại log theo chữ ký (Fortigate, Palo Alto, Cisco…), AI đề xuất regex cho log lạ, upload theo luồng cho file lớn, chọn múi giờ log.

### Kiểm thử thật với ClickHouse (08/11/2026) — đã trả nợ #1
- T3 chạy thật: nạp ngày 1 = 50; `impact` báo "thay thế sẽ mất 20"; thêm vào = 80; nạp lại = 80 (bỏ qua 30 trùng); thay thế = 30. `event_raw` luôn khớp bảng chính.
- Nạp thật 8 file mẫu qua `POST /api/ingest/commit`: 8/8 thành công, số dòng trong ClickHouse = số dòng đã nạp.
- **Lỗi thật tìm ra nhờ nạp thật:** nháp CEF/XML gán `event_code` kiểu số (do `sig_id=100`), nhưng cột đích là chuỗi → ClickHouse từ chối chèn. Test chạy thử không thấy vì không chèn. Sửa: kiểu trong nháp lấy theo SCHEMA của cột đích (`_type_for_column`) + 2 test; đã dọn dữ liệu `tmp_*` sau thử.
- Test toàn bộ: 227 đạt + 4 hỏng có sẵn.
