# Dựng môi trường phát triển

## Yêu cầu
- Python 3.12 + [uv](https://docs.astral.sh/uv/)
- podman hoặc docker

## Cách nhanh nhất

```bash
uv sync
docker compose up -d clickhouse postgres     # hoac: podman compose

uv run python -m app.data.migrate --fixture  # ClickHouse: 5 file SQL + du lieu mau
uv run python -m app.db.migrate              # PostgreSQL: 13 bang

uv run python scripts/verify_clickhouse.py   # 27 phep kiem bao mat
uv run python scripts/verify_postgres.py     #  8 phep kiem rang buoc
```

## Tạo tenant và mời quản trị viên

Từ thư mục gốc, sau khi chạy migration cho cả hai CSDL, dùng email Google của quản trị viên đầu tiên:

```powershell
uv run python -m scripts.create_tenant --id northwind --name "Công ty Northwind" --admin-email admin@example.com
```

Lệnh dùng kết nối và mẫu tài khoản trong `.env`. Khi chạy từ máy Windows với cấu hình cổng mặc định của `docker-compose.yml`, đặt `POSTGRES_PORT=5433` và `CLICKHOUSE_PORT=8123` trong `.env`.

Sau khi kiểm tra quyền đọc và bộ lọc tenant trong ClickHouse, lệnh kích hoạt tổ chức và in liên kết mời có hiệu lực 24 giờ. Gửi liên kết cho đúng người nhận. Nếu bị ngắt, chạy lại cùng lệnh để tiếp tục. Với tenant đã hoạt động, dùng `scripts.auth_invite` khi cần cấp lại lời mời.

## Ba kho dữ liệu

| Kho | Chứa gì | Migration |
|---|---|---|
| ClickHouse | log đã chuẩn hoá, bảng đếm sẵn, bản ghi gốc | `app.data.migrate` |
| PostgreSQL | người dùng, quy tắc ánh xạ, hội thoại, kiểm toán | `app.db.migrate` |
| ChromaDB | tài liệu MITRE, danh mục cột, câu hỏi mẫu | (chưa làm) |

## Bộ cột chung

Khai báo **một lần** ở `app/data/schema.py`, sinh ra mọi thứ khác:

```bash
uv run python -m app.data.schema --stats
uv run python -m app.data.schema --ddl     --out database/clickhouse/01_schema.sql
uv run python -m app.data.schema --catalog --out schema/soc_unified_events.json
```

Sửa schema thì **sửa `schema.py` rồi sinh lại**, đừng sửa tay file `.sql`.

## Lưu ý đã vấp phải

**Đừng dựa vào `docker-entrypoint-initdb.d`.** Thư mục đó chỉ chạy khi volume dữ
liệu còn rỗng, và mọi lần sửa file SQL sau đó đều bị bỏ qua **âm thầm**. Luôn dùng
`app.data.migrate`. (Trên podman/Windows nó còn không chạy lần nào.)

**Muốn dựng lại từ đầu:**

```bash
uv run python -m app.data.migrate --reset --fixture   # xoa database soc
uv run python -m app.db.migrate --reset               # xoa schema public
```

**podman trên Windows** có thể kẹt cổng sau khi xoá container. Đổi cổng là xong:

```bash
uv run python -m app.data.migrate --port 18456
```

## Chạy thử không cần compose

```bash
podman run -d --rm --name ch-dev -p 18456:8123 \
  -e CLICKHOUSE_USER=soc_admin -e CLICKHOUSE_PASSWORD=soc_pass \
  -e CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1 \
  docker.io/clickhouse/clickhouse-server:latest

podman run -d --rm --name pg-dev -p 15432:5432 \
  -e POSTGRES_DB=soc_meta -e POSTGRES_USER=soc_app -e POSTGRES_PASSWORD=soc_app_pass \
  docker.io/library/postgres:16-alpine

uv run python -m app.data.migrate --port 18456 --fixture
uv run python -m app.db.migrate --dsn postgresql://soc_app:soc_app_pass@localhost:15432/soc_meta
uv run python scripts/verify_clickhouse.py --port 18456
uv run python scripts/verify_postgres.py --dsn postgresql://soc_app:soc_app_pass@localhost:15432/soc_meta
```

`CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1` là **bắt buộc**: thiếu nó thì `soc_admin`
không tạo được role/user, nên `05_grants.sql` (tài khoản riêng từng khách hàng +
row policy) không chạy được.
