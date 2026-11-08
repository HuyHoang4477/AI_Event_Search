# Dashboard "Tổng quan" — cách đọc và cách hoạt động

> Cập nhật 08/11/2026. Code: `app/api/routes_dashboard.py`, `frontend/src/app/dashboard/page.jsx`.
> Bài toán ban đầu: nhiều nguồn log nhưng trang không cho biết đang xem log nào, số liệu gộp
> chung, tài khoản hệ thống Windows che mất người thật.

## 1. Bố cục (đọc từ trên xuống)

1. **Hàng điều khiển (cố định một hàng):** khoảng thời gian (24 giờ / 7 ngày / 30 ngày),
   ô **Ẩn tài khoản hệ thống**, "Dữ liệu tới …" + nút Làm mới.
2. **Hàng chip nguồn log:** `Tất cả` + một chip cho mỗi nguồn (tên ngắn, số sự kiện trong
   khoảng). Chấm màu: xanh = collector đang gửi, đỏ = im lặng, cam = tạm dừng, xám = nạp từ
   file. Nguồn không có sự kiện trong khoảng thì mờ đi. **Bấm một chip để cả trang chỉ xem nguồn đó.**
3. **Cần chú ý:** nổi bật (cam, hoặc đỏ nếu có dấu hiệu MITRE). Rỗng thì chỉ một dòng "✓ Không có gì cần chú ý".
4. **Dải bốn số:** Sự kiện · Xác thực thất bại · Tài khoản người dùng · IP bên ngoài.
5. **Dấu hiệu tấn công (MITRE):** ba thẻ; **bấm để mở cửa sổ giải thích** (định nghĩa, ngưỡng,
   trạng thái hiện tại, nên làm gì, liên kết MITRE).
6. **Biểu đồ:** cột theo thời gian (xanh thành công / đỏ thất bại / xám khác), theo loại, theo kết quả.
7. **Xuất hiện nhiều nhất** và **Sự kiện gần nhất** (bấm để hỏi AI / mở chi tiết).

Giờ hiển thị theo **múi giờ của trình duyệt** (backend trả UTC có `Z`).

## 2. API: `GET /api/dashboard/overview`

Tham số: `hours` (1–720), `field` (cột cho "xuất hiện nhiều nhất"), **`source`** (lọc một
`source_key`, rỗng = tất cả), **`hide_system`** (mặc định `true`).

Trả về trong **một** lần gọi (các truy vấn con chạy song song, lỗi từng khối cô lập trong `errors`):

| Khối | Ghi chú |
|---|---|
| `summary`, `previous` | các thẻ số và kỳ trước để so ▲/▼ |
| `timeline`, `by_category`, `by_outcome`, `top`, `recent` | chịu ảnh hưởng của `source` và `hide_system` |
| `sources` | **luôn tất cả nguồn**: tên, số sự kiện/máy/thất bại trong khoảng, sự kiện mới nhất, `kind` (`agent`/`file`), trạng thái collector |
| `attention` | dữ liệu có cấu trúc: máy có xác thực thất bại, collector im lặng/báo lỗi (giao diện tự viết câu) |
| `signals` | MITRE, **luôn tất cả nguồn**; mỗi mục có `rule` (ngưỡng bằng lời) và `data_available` |
| `hidden_system` | số sự kiện đang bị ẩn |

Kết quả đệm 20 giây theo `(tenant, hours, field, source, hide_system)`. `source` được kiểm bằng
regex (`^[A-Za-z0-9_.-]{1,64}$`) và đi qua `_esc`; sai → 400, không thành "lỗi khối".

## 3. Quy tắc cần biết

- **"Bây giờ" neo theo sự kiện mới nhất** của tenant (không phải giờ máy), vì log có thể cũ.
  Vì vậy nguồn có dữ liệu tháng 3/2026 hiện "0 sự kiện trong 24 giờ" khi tenant có dữ liệu tháng 11.
- **Tài khoản hệ thống** (`_IS_SYS`): `system`, `local service`, `network service`,
  `anonymous logon`, `dwm-*`, `umfd-*`, tên kết thúc bằng `$`. Sự kiện không có tên tài khoản
  (vd. thất bại ở màn hình khoá) **không** bị ẩn.
- **IP bên ngoài**: không đếm `127.0.0.1` (log đăng nhập tại máy chỉ có IP đó).
- **"Tài khoản người dùng"**: không đếm tên rỗng.
- **`data_available`** (MITRE): phân biệt "Không phát hiện" (có log phù hợp, không vượt ngưỡng) với
  "Chưa có dữ liệu" (chưa có log loại đó: T1110/T1078 cần `authentication`; T1046 cần `web`/`network`).
- **Cần chú ý** do quy tắc cố định, **không dùng AI**; nút "Hỏi AI" chỉ điền sẵn câu hỏi vào màn hình
  hỏi đáp, người dùng vẫn gửi và duyệt như thường.

## 4. Sửa nội dung

- Giải thích MITRE: hằng số `MITRE_INFO` ở đầu `page.jsx` (tiếng Việt, soạn tay; nên có người
  chuyên ngành xem lại nếu trích dẫn trong báo cáo).
- Ngưỡng: `app/detect/signatures.yaml`; lời diễn giải ngưỡng: `_signal_rule()` trong `routes_dashboard.py`.
- Nhãn tiếng Việt của loại/kết quả: `LOAI`, `KETQUA` trong `page.jsx`.
- Danh sách tài khoản hệ thống: `_IS_SYS` trong `routes_dashboard.py`.

## 5. Kiểm thử

`tests/test_dashboard_overview.py`: đủ khối và có đệm, lỗi một khối không làm hỏng cả trang, nạp dữ liệu
xoá đệm đúng tenant, **`source` và `hide_system` vào SQL**, `source` độc hại bị từ chối, dải nguồn và
"cần chú ý" có cấu trúc (collector offline, nhóm thất bại).
