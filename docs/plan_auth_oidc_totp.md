# Kế hoạch đăng nhập và đăng ký Google OIDC + TOTP

## Phạm vi

- Đăng nhập bằng Google OpenID Connect (OIDC); xác thực yếu tố thứ hai bằng TOTP qua Google Authenticator. Google Authenticator tạo mã TOTP, không phải dịch vụ Google gửi OTP.
- Đăng ký theo lời mời gắn tenant; chỉ cấp phiên nghiệp vụ sau khi xác thực cả hai yếu tố.

## Hiện trạng

- `app/api/routes_auth.py` tra email nhưng không kiểm mật khẩu; `/api/auth/users` công khai tài khoản demo.
- `app/api/deps.py::current_user()` chấp nhận token có thể tự tạo dạng `Bearer <tenant>:<user_id>` và gán role `analyst`.
- `database/postgres/001_init.sql` gắn user với tenant và chỉ ràng buộc email duy nhất trong từng tenant. ClickHouse có tài khoản và row policy theo tenant.
- `frontend/src/app/login/page.jsx` chọn người dùng demo; cần cập nhật `frontend/src/lib/api/` và các nơi gửi token.

## Kiến trúc đề xuất

- FastAPI làm OIDC confidential client, dùng authorization code + PKCE S256; tạo `state`, `nonce`, verifier ngắn hạn, dùng một lần.
- Callback xác minh state, đổi code và kiểm chữ ký Google ID token qua JWKS, `iss`, `aud`, `exp`, `nonce`, `email_verified`. Liên kết identity theo `(issuer, sub)`; không tự liên kết tài khoản chỉ vì email trùng.
- Cấp session opaque ngẫu nhiên, lưu hash trong PostgreSQL, cookie `HttpOnly`, `Secure`, `SameSite=Lax`; xoay session sau OIDC và sau MFA. Session `pending_mfa` không truy cập được API nghiệp vụ.
- Kiểm CSRF token và Origin cho thao tác thay đổi trạng thái; cấu hình CORS allowlist và HTTPS ngoài local.
- Tenant và role lấy từ membership được server xác thực, không tin body hay lựa chọn tenant của client. Nếu identity có nhiều tenant, chỉ cho chọn membership hợp lệ.

## Đăng ký và đăng nhập

1. Admin tạo lời mời dùng một lần, có hạn, gắn email, tenant và role; mặc định role `analyst`.
2. Người dùng mở lời mời và đăng nhập Google; callback kiểm identity, email và lời mời, tạo user/membership trong transaction, rồi cấp session `pending_mfa`.
3. Backend sinh secret TOTP, hiển thị QR `otpauth://` qua HTTPS; chỉ kích hoạt sau khi xác minh mã đầu tiên. Sinh recovery code dùng một lần, chỉ lưu hash và hiển thị một lần.
4. Lần đăng nhập sau, người dùng xác thực Google rồi nhập TOTP hoặc recovery code. Chỉ sau đó cấp session `authenticated`.
5. Logout thu hồi session và xóa cookie. Khi mất thiết bị, dùng recovery code; nếu hết mã, admin xác minh danh tính, thu hồi phiên và reset MFA có audit.

## Dữ liệu và bảo mật

- Thêm migration PostgreSQL: `auth_identities` (issuer, subject, user; unique issuer/subject), `auth_sessions` (hash, user, tenant, trạng thái, expiry, revoked), `auth_invitations` (hash, email, tenant, role, expiry, consumed), `auth_totp` (secret mã hóa, trạng thái, counter), `auth_recovery_codes` (hash, consumed), `oidc_transactions` (state, nonce, verifier, expiry).
- Nếu một identity thuộc nhiều tenant, dùng bảng liên kết identity/membership; quyết định mô hình trước migration.
- Mã hóa secret TOTP bằng authenticated encryption; lưu khóa ngoài database, có key version và quy trình rotation. Không log secret, OTP, QR, authorization code hoặc token.
- Chống replay bằng cập nhật counter TOTP atomic; giới hạn thử theo user/IP, hết hạn challenge, đồng bộ thời gian server và audit thất bại.

## API và thay đổi dự kiến

Các endpoint sau chưa tồn tại:

- `GET /api/auth/google/start`, `GET /api/auth/google/callback`: OIDC.
- `POST /api/auth/mfa/setup`, `/api/auth/mfa/confirm`, `/api/auth/mfa/verify`, `/api/auth/mfa/recovery`: thiết lập và xác minh TOTP.
- `POST /api/auth/logout`, `GET /api/auth/me`; thêm API quản lý lời mời có kiểm quyền admin.
- Thay `current_user()` bằng kiểm session, MFA, user, tenant, membership và role thật; rà soát mọi route, drilldown và background task.
- Thay trang login demo bằng Google, OTP, QR và recovery; API client gửi cookie và CSRF. Loại token demo và `/auth/users` khỏi production.
- Cấu hình Google Cloud consent screen, OAuth client, redirect URI cho từng môi trường và scope `openid email profile`; giữ secret ngoài mã nguồn.

## Các giai đoạn

1. Chốt chính sách lời mời, tenant, role, thời hạn phiên, recovery và quản lý khóa; chuẩn bị Google Cloud, staging HTTPS.
2. Viết migration, ràng buộc, backup và rollback; lên quy trình liên kết tài khoản hiện hữu bằng lời mời xác minh.
3. Xây OIDC, session, TOTP, recovery, rate limit và audit.
4. Tích hợp frontend, dependency xác thực, CORS/CSRF và kiểm quyền tenant/role; vô hiệu cơ chế demo trong production.
5. Kiểm thử staging, diễn tập migration và khôi phục; triển khai, giám sát. Rollback thu hồi session mới và không bật lại token demo trong production.

## Kiểm thử và nghiệm thu

- OIDC: state/nonce sai hoặc tái sử dụng, chữ ký/issuer/audience sai, code hết hạn, email chưa xác minh đều không tạo phiên hợp lệ.
- Lời mời: hết hạn, dùng lại, sai email, tenant bị khóa không tạo user dang dở; email trùng giữa tenant không cho chiếm tài khoản.
- MFA: mã đúng/sai/hết hạn, replay, rate limit, recovery code dùng một lần; `pending_mfa` bị chặn ở mọi API bảo vệ.
- Session: logout, expiry, rotation, cookie flags, CSRF, origin sai; token demo bị từ chối.
- Tenant: tài khoản ACME không thể đọc run, drilldown hoặc ClickHouse của Globex bằng cách sửa request; kiểm role admin ở server.
- Unit test bằng provider giả và đồng hồ cố định; integration test PostgreSQL/ClickHouse; E2E trên staging HTTPS bằng Google test client. Nghiệm thu khi luồng hoàn chỉnh và kiểm thử bảo mật đạt, audit không chứa bí mật.

## Tài liệu tham khảo

- https://developers.google.com/identity/openid-connect/openid-connect
- https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
- https://www.rfc-editor.org/rfc/rfc6238
