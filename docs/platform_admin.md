# Hướng dẫn quản trị viên hệ thống

Quản trị viên hệ thống quản lý tất cả công ty tại trang **Quản lý công ty**. Bạn có thể dùng một tài khoản Google để tạo công ty đầu tiên ngay cả khi hệ thống chưa có thành viên nào. Quyền xem dữ liệu sự kiện vẫn phụ thuộc vào tư cách thành viên trong từng công ty.

## 1. Cấp quyền cho tài khoản Google

Mở tệp `.env` ở thư mục gốc của dự án. Đặt hai biến dưới đây và thay `quantri@example.com` bằng **một địa chỉ Google do bạn quản lý**. Ứng dụng cần có cấu hình đăng nhập Google và xác thực hai bước (TOTP) đang hoạt động.

```dotenv
AUTH_REQUIRED=true
PLATFORM_ADMIN_EMAIL=quantri@example.com
```

Từ thư mục gốc, chạy lệnh sau trong PowerShell để Docker Compose nạp cấu hình mới. Backend tự cập nhật cấu trúc PostgreSQL khi khởi động.

```powershell
docker compose up -d --build backend
```

## 2. Đăng nhập lần đầu

1. Mở [trang đăng nhập](http://localhost:5173/login). Nếu đang dùng tài khoản khác hoặc đã đăng nhập trước khi cấp quyền, hãy đăng xuất.
2. Chọn đăng nhập bằng Google và dùng đúng email đã đặt trong `PLATFORM_ADMIN_EMAIL`. Tài khoản quản trị hệ thống mới có thể đăng nhập trực tiếp mà không cần lời mời từ công ty.
3. Nếu được yêu cầu thiết lập TOTP, quét mã QR bằng ứng dụng xác thực, nhập mã hiện tại và lưu các mã khôi phục. Nếu đã thiết lập, nhập mã để hoàn tất đăng nhập.
4. Kiểm tra mục **Vai trò** hiển thị **Quản trị viên hệ thống**, rồi chọn **Quản lý công ty**. Với cấu hình Docker của dự án, bạn cũng có thể mở [trang quản lý công ty](http://localhost:5173/companies).

## 3. Tạo công ty và bàn giao cho admin

1. Trong biểu mẫu **Tạo công ty**, nhập mã công ty (ví dụ `northwind`), tên hiển thị và email Google của người sẽ quản trị công ty đó. Dùng địa chỉ chưa liên kết với tài khoản trong hệ thống.
2. Bấm **Tạo công ty và lời mời**. Khi hoàn tất, công ty xuất hiện trong danh sách với trạng thái **Đang hoạt động**.
3. Sao chép liên kết mời đang hiển thị và gửi riêng cho người nhận. Liên kết có hiệu lực **24 giờ**. Người nhận mở liên kết và đăng nhập bằng đúng email đã được mời.

## 4. Quản lý công ty đã có

| Việc cần làm | Thao tác trên dòng của công ty |
| --- | --- |
| Mời thêm admin hoặc cấp lại liên kết đã hết hạn | Chọn **Mời admin**, nhập email Google của người nhận, bấm **Tạo liên kết mời** rồi sao chép và gửi liên kết. Công ty cần ở trạng thái **Đang hoạt động**. |
| Tạm dừng truy cập | Chọn **Tạm khóa**, kiểm tra tên công ty trong hộp xác nhận rồi đồng ý. Thành viên bị dừng truy cập vào công ty và các yêu cầu mới từ collector của công ty bị chặn. |
| Mở lại công ty | Chọn **Kích hoạt lại**. Khi trạng thái trở về **Đang hoạt động**, thành viên và collector có thể truy cập lại. |
| Tiếp tục tạo công ty bị gián đoạn | Nếu thấy **Chưa cấp phát xong**, khắc phục lỗi được báo rồi gửi lại biểu mẫu **Tạo công ty** với đúng mã, tên và email ban đầu. |

## 5. Chuyển hoặc thu hồi quyền hệ thống

Để bàn giao, thay giá trị `PLATFORM_ADMIN_EMAIL` bằng email của người tiếp quản. Để thu hồi quyền mà chưa chọn người thay, đặt `PLATFORM_ADMIN_EMAIL=`. Trong cả hai trường hợp, chạy lại lệnh Docker Compose ở bước 1. Backend kiểm tra email đang cấu hình trên mỗi yêu cầu quản trị. Người tiếp quản cần đăng nhập lại bằng Google và hoàn tất MFA.

Nếu đã đăng nhập mà chưa thấy **Quản lý công ty**, kiểm tra lần lượt email trên màn hình tài khoản, giá trị `AUTH_REQUIRED=true` và việc nạp lại backend sau khi sửa `.env`. Sau đó đăng xuất và đăng nhập lại để tạo phiên mới.

Hướng dẫn tạo tenant bằng dòng lệnh nằm trong [Tạo tenant và mời quản trị viên đầu tiên](create_tenant.md).
