# Tạo tenant và mời quản trị viên đầu tiên

Chạy lệnh sau trong PowerShell từ thư mục gốc của dự án. Thay `northwind`, tên tổ chức và email bằng thông tin của tenant cần tạo.

```powershell
uv run python -m scripts.create_tenant --id northwind --name "Công ty Northwind" --admin-email admin@example.com
```

| Tham số | Giá trị cần nhập |
| --- | --- |
| `--id` | Mã tổ chức dài 1–100 ký tự, bắt đầu bằng chữ cái thường. Các ký tự tiếp theo có thể là `a–z`, `0–9`, dấu gạch dưới hoặc dấu gạch ngang. |
| `--name` | Tên hiển thị của tổ chức. Đặt tên có khoảng trắng trong dấu ngoặc kép. |
| `--admin-email` | Email Google của quản trị viên đầu tiên. Chọn địa chỉ chưa liên kết với một tài khoản Google trong hệ thống. |

## Chuẩn bị khi chạy lần đầu
nqh
- Khởi chạy PostgreSQL và ClickHouse, rồi áp dụng migration của dự án. Script cần cột `tenants.provisioning` trong PostgreSQL và các role `tenant_ai_role`, `tenant_explorer_role` trong ClickHouse. [Hướng dẫn dựng môi trường](../README_SETUP.md)
- Kiểm tra `.env` trỏ đúng môi trường cần tạo tenant. Nếu chạy lệnh từ máy Windows với Docker Compose của repo, PostgreSQL dùng cổng `5433` và ClickHouse dùng cổng `8123`. Tài khoản quản trị ClickHouse cần quyền tạo user, tạo row policy và cấp role.
- Đặt `AUTH_FRONTEND_URL` thành địa chỉ giao diện mà người nhận có thể mở. Script dùng địa chỉ này để tạo liên kết mời.

## Khi lệnh thành công

Terminal in thông báo **Đã kích hoạt** kèm mã tenant và một liên kết mời **có hiệu lực 24 giờ**. Người chạy lệnh gửi riêng liên kết đó cho quản trị viên. Người nhận mở liên kết rồi đăng nhập Google bằng đúng email trong `--admin-email`.

Trước khi kích hoạt, script giữ tenant ở trạng thái `suspended`, tạo hai tài khoản ClickHouse chỉ đọc và áp dụng bộ lọc theo `tenant_id`. Script dùng từng tài khoản để kiểm tra phạm vi dữ liệu. Chỉ tài khoản tra cứu dành cho người dùng được đọc log thô của tenant. Khi các kiểm tra đạt, script chuyển tenant sang `active` và tạo lời mời quyền `admin` trong cùng một giao dịch PostgreSQL.

## Chạy lại và cấp lại lời mời

| Tình huống | Cách xử lý |
| --- | --- |
| Lệnh bị ngắt khi đang cấp phát | Khắc phục lỗi kết nối hoặc quyền được báo, rồi chạy lại **cùng lệnh** với cùng cấu hình ClickHouse. Script tiếp tục phần cấp phát đang dở. |
| Lệnh báo thiếu cột `provisioning` | Chạy `uv run python -m app.db.migrate` trên đúng PostgreSQL, rồi chạy lại lệnh tạo tenant. |
| Lệnh báo mã tenant, tài khoản ClickHouse hoặc row policy đã tồn tại | Đối chiếu mã tổ chức và cấu hình với tenant hiện có. Nếu đang tiếp tục một lần cấp phát, dùng lại tên, email và cấu hình ban đầu. |
| Tenant đã hoạt động nhưng liên kết mời đã hết hạn hoặc bị mất | Dùng lệnh bên dưới để cấp lời mời mới cho đúng email. Chạy lại lệnh tạo với cùng mã và tên chỉ trả về thông báo tenant đã hoạt động. |

```powershell
uv run python -m scripts.auth_invite --tenant northwind --email admin@example.com --role admin
```

## Quản trị viên quản lý tất cả công ty

Để cấp quyền cho một người vận hành, đặt `PLATFORM_ADMIN_EMAIL` trong `.env` của backend thành **một địa chỉ Google** do người đó quản lý. Giá trị trống giữ chức năng quản trị hệ thống ở trạng thái chưa cấp quyền. Tính năng dùng `AUTH_REQUIRED=true`, đăng nhập Google và MFA.

Nếu dùng Docker Compose, nạp lại cấu hình bằng lệnh sau từ thư mục gốc. Backend tự chạy migration khi khởi động.

```powershell
docker compose up -d --build backend
```

Người quản trị đăng nhập lại Google bằng email đã cấu hình, thiết lập hoặc xác minh TOTP, rồi chọn **Quản lý công ty**. Tài khoản mới có thể đăng nhập trực tiếp trước khi công ty đầu tiên được tạo.

Tại trang `/companies`, người quản trị có thể tạo công ty cùng lời mời admin đầu tiên, cấp lời mời admin mới, tạm khóa và kích hoạt lại công ty. Tạm khóa dừng quyền truy cập ứng dụng và tiếp nhận yêu cầu từ collector của công ty đó. Công ty đang cấp phát dở cần hoàn tất quy trình tạo trước khi đổi trạng thái.

Để chuyển quyền, đổi email trong cấu hình và nạp lại backend. Quyền quản lý công ty được kiểm tra lại theo cấu hình hiện tại trên mỗi yêu cầu. Dữ liệu sự kiện vẫn được truy cập theo tư cách thành viên của từng công ty.
