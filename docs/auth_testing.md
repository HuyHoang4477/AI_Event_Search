# Cấu hình và kiểm thử Google OIDC + Google Authenticator

## 1. Chuẩn bị

Để chạy nhanh trong môi trường local mà không qua Google OAuth/TOTP, đặt:

```dotenv
APP_ENV=development
AUTH_REQUIRED=false
```

Chế độ này chỉ được phép ở `development` hoặc `test`, dùng principal dev
cấu hình trong `AUTH_DEV_*` và không được bật khi triển khai production. Mặc
định an toàn là `AUTH_REQUIRED=true`.

Khi dùng chế độ bypass, có thể mở trực tiếp các trang ứng dụng; không cần tạo
invitation. Các bước Google OAuth bên dưới chỉ áp dụng khi
`AUTH_REQUIRED=true`.

## Lab local độc lập với tenant/admin ảo

Stack này dùng Compose project, volumes và cổng localhost riêng, không dùng
hoặc reset dữ liệu của stack thông thường. Trong PowerShell tại thư mục gốc:

```powershell
if (Test-Path .env.lab) { throw ".env.lab already exists; preserve it and edit it instead." }
Copy-Item .env.lab.example .env.lab
docker compose -p aes-lab --env-file .env.lab up -d --build
docker compose -p aes-lab --env-file .env.lab exec backend python -m scripts.provision_dev_tenant
```

Mở `http://localhost:15173`. Lab dùng tenant `lab` và admin ảo
`lab-admin@example.invalid`; không cần Google hoặc OTP. Lệnh provision có thể
chạy lại an toàn và chỉ hoạt động khi auth bypass được bật trong development
hoặc test. Để đổi tenant/email, sửa các biến `AUTH_DEV_*` tương ứng trong
`.env.lab` trước khi khởi động. Không công khai các cổng này lên mạng dùng
chung hoặc dùng cấu hình này ngoài máy phát triển local.

Dừng riêng lab nhưng giữ lại dữ liệu:

```powershell
docker compose -p aes-lab --env-file .env.lab down
```

Chỉ xóa dữ liệu/volumes của lab khi muốn reset:

```powershell
docker compose -p aes-lab --env-file .env.lab down -v
```

Khi xóa volumes, luôn giữ đúng `-p aes-lab`; stack thông thường và dữ liệu của
nó không bị ảnh hưởng.

Backend dùng Google authorization code flow + PKCE, session cookie phía server và TOTP bắt buộc. Người mới có thể đăng ký Google và gửi yêu cầu vào tenant hiện hữu; admin duyệt trên giao diện. Lời mời trực tiếp vẫn dùng được. Phiên chờ OTP tồn tại 10 phút; phiên hoàn tất mặc định 8 giờ. Token demo không còn hoạt động.

## Luồng mới: đăng ký và duyệt trên web

Migration `005_registration.sql` thêm bảng người chờ duyệt, phiên đăng ký và yêu cầu tham gia. Chạy `uv run python -m app.db.migrate` rồi restart backend sau khi cập nhật code.

1. Admin đã có tài khoản vào `/users` (menu **Quản lý người dùng**). Trang hiển thị mã tenant, ví dụ `acme`, để chia sẻ cho đồng nghiệp.
2. Người mới mở `/login`, chọn **Đăng nhập / Đăng ký bằng Google**, nhập mã tổ chức và lời nhắn rồi gửi yêu cầu. Không cần URL mời hoặc lệnh terminal.
3. Admin vào `/users`, chọn vai trò và **Phê duyệt** hoặc **Từ chối**. Chỉ thấy/xử lý yêu cầu trong tenant của mình. Quyết định được ghi audit.
4. Trang đăng ký tự cập nhật mỗi 10 giây. Khi được duyệt, bấm **Đăng nhập để tiếp tục**, đăng nhập Google lại và thiết lập TOTP.
5. Lần sau đăng nhập Google + TOTP trực tiếp, không gửi yêu cầu lại. Người bị từ chối có thể gửi lại yêu cầu.

Phiên đăng ký tồn tại 24 giờ, không có quyền API nghiệp vụ, xem log hoặc thiết lập MFA. Người mới không được tự chọn role. Mỗi Google identity vẫn chỉ gắn một tenant. Admin không tự thay đổi role của mình.

Admin có thể tạo lời mời trên `/users` bằng email và role rồi sao chép URL gửi người nhận. Chưa tự động gửi thư. CLI ở phần 4 chỉ còn cần cho bootstrap admin đầu tiên.

Trong PowerShell tại thư mục gốc:

```powershell
uv sync
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Lưu khóa sinh ra vào `.env`, giữ ổn định qua các lần restart. Thay khóa sẽ khiến secret TOTP đang lưu không giải mã được.

## 2. Tạo Google OAuth client

1. Trong Google Cloud Console chọn/tạo project, cấu hình Google Auth Platform: Branding, Audience, Data Access.
2. Nếu ứng dụng ở trạng thái Testing và Audience External, thêm Gmail của bạn vào test users.
3. Tạo OAuth client loại Web application; đăng ký redirect URI chính xác: `http://127.0.0.1:8000/api/auth/google/callback`.
4. Sao chép Client ID và Client secret vào `.env` backend. Dùng duy nhất hostname `127.0.0.1` trong hướng dẫn này, không trộn với localhost.

```dotenv
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/api/auth/google/callback
AUTH_FRONTEND_URL=http://127.0.0.1:3000
AUTH_COOKIE_SECURE=false
AUTH_ENCRYPTION_KEY=paste-generated-fernet-key
AUTH_SESSION_HOURS=8
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
```

`AUTH_COOKIE_SECURE=false` chỉ dành cho test HTTP local. Khi triển khai HTTPS đặt `true`, cập nhật origin/redirect URI trên cả Google và backend. Không commit `.env` hay khóa thật.

Trong `frontend/.env.local`:

```dotenv
NEXT_PUBLIC_API_GATEWAY_URL=http://127.0.0.1:8000
```

## 3. Database và khởi chạy

```powershell
docker compose up -d postgres clickhouse
uv run python -m app.db.migrate
uv run python -m app.data.migrate
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Migration PostgreSQL mới là `004_auth.sql`. Không dùng `--reset` trên database có dữ liệu cần giữ. Migration chưa được tự động chạy bởi endpoint đăng nhập.

Mở terminal khác:

```powershell
cd frontend
npm install
npm run dev -- --hostname 127.0.0.1
```

## 4. Tạo lời mời đầu tiên

Tại thư mục gốc, dùng đúng email Google sẽ đăng nhập:

```powershell
uv run python -m scripts.auth_invite --tenant acme --email your-google-email@gmail.com --role admin
```

Khi backend chạy bằng Docker Compose, lệnh trên chạy trên máy host và phải
kết nối tới cổng PostgreSQL được publish là `5433`. Các giá trị host-local
trong `.env` phải dùng `POSTGRES_PORT=5433` và `AUTH_FRONTEND_URL` phải trỏ
tới frontend đang chạy ở `http://localhost:5173`.

CLI chỉ dùng bởi người vận hành có quyền database. Tenant `acme` được seed bởi migration; không tự tạo tenant ClickHouse mới. Lời mời có hạn 24 giờ. Nếu email đã có trong tenant, lời mời liên kết tài khoản hiện hữu và giữ role hiện hữu; `--role` áp dụng cho user mới. Không ghi đè identity đã liên kết.

Mở URL mà CLI in ra. Chọn Google đúng email. Tài khoản chưa có identity và không có lời mời sẽ được dẫn đến form yêu cầu tham gia. Mỗi identity Google liên kết một user/tenant; chưa có chức năng chuyển tenant.

## 5. Test end-to-end

1. Mở lời mời, chọn Google; sau callback trình duyệt quay về `/login`, hiện email và nút thiết lập Authenticator.
2. Bấm thiết lập. Trên điện thoại, Google Authenticator → thêm tài khoản → quét QR; có thể nhập khóa thủ công. Đồng bộ thời gian điện thoại.
3. Nhập mã 6 số. Lưu 8 recovery codes hiển thị một lần, rồi vào hệ thống. `GET /api/auth/me` phải trả tenant/role chính xác.
4. Vào `/login`, đăng xuất, đăng nhập Google lại. Lần này nhập TOTP, không thiết lập QR mới. Nếu vừa dùng mã đó, đợi mã mới (chống replay).
5. Đăng xuất/đăng nhập lại, chọn dùng mã khôi phục; mỗi mã chỉ dùng một lần. Mã khôi phục cho phép đăng nhập, chưa có UI thay thiết bị hoặc sinh lại recovery codes.
6. Trong DevTools → Application → Cookies, kiểm `aes_session` là HttpOnly; Network không được có Bearer token demo. Session ID thay đổi sau MFA.

## 6. Test âm

- Không cookie hoặc gửi `Authorization: Bearer acme:1`: API được bảo vệ trả 401.
- Chưa qua OTP: gọi `/api/auth/me` hoặc `/api/chat` trả 401.
- Gửi POST thiếu `Origin` hoặc `X-CSRF-Token`: trả 403. API client tự lấy CSRF từ `/api/auth/status`.
- Sai OTP quá 5 lần/5 phút/user: trả 429. Có giới hạn IP bổ sung. Chờ 5 phút rồi thử lại.
- Lời mời sai email, hết hạn hoặc đã dùng: không đăng ký identity mới.
- Callback sai state/cookie hoặc phát lại callback: trả 400.
- `/api/auth/users`, `/api/auth/login` cũ: trả 410.
- Admin có thể `POST /api/auth/invitations` với JSON `{"email":"person@gmail.com"}` để tạo lời mời analyst trong tenant của mình. Analyst gọi phải trả 403.

## 7. Kiểm thử tự động

```powershell
uv run pytest tests/test_auth_identity.py -q -p no:cacheprovider
cd frontend
npm run build
```

Các test auth cũ trong `tests/test_api.py` dùng token demo cần chuyển sang session fixture trước khi chạy integration suite đầy đủ. Unit test mới không thay thế test Google callback thật và integration PostgreSQL. Chưa có Google credentials thì không thể xác nhận end-to-end với Google.

## 8. Phạm vi vận hành còn lại

### Lỗi ImmatureSignatureError

Token có `iat`/`nbf` đi trước giờ backend. Backend cho dung sai tối đa 30 giây với các mốc thời gian JWT, vẫn kiểm chữ ký, issuer, audience và nonce. Nếu còn lỗi: Windows Settings → Time & language → Date & time → bật Set time automatically → Sync now. Nếu backend chạy trên máy/VM khác, đồng bộ giờ tại chính máy đó. Sau khi đồng bộ, bắt đầu lại từ URL lời mời hoặc trang đăng nhập, không refresh callback đã dùng.

- Chưa có trang quản trị lời mời, reset MFA khi mất toàn bộ recovery codes, đa tenant/identity hoặc quản lý phiên thiết bị.
- Đã có audit thành công OIDC/MFA; cần bổ sung audit thất bại/khôi phục chi tiết và job dọn transaction/session/throttle hết hạn trước khi đưa production.
- Hạn chế truy cập `/api/health/detail` ở hạ tầng khi public dịch vụ; endpoint cũ có thông tin chẩn đoán.

## Tham khảo

- [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect)
- [PyOTP: replay protection và rate limiting](https://pyauth.github.io/pyotp/)
