#!/usr/bin/env bash
# Cài AI Event Search collector thành dịch vụ systemd: tự chạy nền, tự khởi động cùng máy.
# Chỉ cần python3 có sẵn của máy; mã agent tải từ máy chủ (không cần git, pip, venv).
#
#   curl -fsSL https://server/api/collectors/install.sh | sudo bash -s -- --url https://server --code <mã cài đặt>
#   curl -fsSL https://server/api/collectors/install.sh | sudo bash -s -- --uninstall
#
# Tuỳ chọn: --backfill 24h|7d|30d|all   --mode journald|file   --log-file /var/log/auth.log
# Chạy lại lệnh cài là cập nhật (giữ checkpoint, không gửi trùng).
set -euo pipefail

# Bọc trong hàm: khi chạy `curl | bash`, bash chỉ thực thi sau khi đã nhận đủ script
# (tải đứt giữa chừng thì không chạy nửa vời), và lệnh con không đọc nhầm stdin.
main() {

APP_DIR=/opt/aes-collector
CONF_DIR=/etc/aes-collector
SVC_USER=aes-collector
# Chạy từ file trong thư mục mã nguồn (bản phát triển) thì dùng mã tại chỗ; chạy qua
# `curl | bash` thì BASH_SOURCE không phải file → tải mã từ máy chủ.
SRC_DIR=""
if [ -f "${BASH_SOURCE[0]:-}" ] && [ -f "$(dirname "${BASH_SOURCE[0]}")/../agent.py" ]; then
  SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

ok()   { printf '\033[32m✔\033[0m %s\n' "$*"; }
step() { printf '\033[36m→\033[0m %s\n' "$*"; }
die()  { printf '\033[31m✘ %s\033[0m\n' "$*" >&2; exit 1; }

URL="" TOKEN="" CODE="" BACKFILL="24h" MODE="" SYSLOG_FILE="" SOURCE="sshd_auth"
ZEEK_LOG_FILE="/opt/zeek/logs/current/conn.log" UNINSTALL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --url) URL="${2:-}"; shift 2 ;;
    --token) TOKEN="${2:-}"; shift 2 ;;
    --code) CODE="${2:-}"; shift 2 ;;
    --backfill) BACKFILL="${2:-}"; shift 2 ;;
    --mode) MODE="${2:-}"; shift 2 ;;
    --log-file) SYSLOG_FILE="${2:-}"; shift 2 ;;
    --source) SOURCE="${2:-}"; shift 2 ;;
    --zeek-log-file) ZEEK_LOG_FILE="${2:-}"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) echo "Xem hướng dẫn trên trang Thu log liên tục"; exit 0 ;;
    *) die "Không hiểu tham số: $1 (xem --help)" ;;
  esac
done

case "$SOURCE" in
  sshd_auth)
    SERVICE=aes-collector
    CONF_FILE=$CONF_DIR/collector.env
    STATE_DIR=/var/lib/aes-collector
    ;;
  zeek_conn)
    SERVICE=aes-collector-zeek
    CONF_FILE=$CONF_DIR/zeek_conn.env
    STATE_DIR=/var/lib/aes-collector-zeek
    ;;
  *) die "--source phải là sshd_auth hoặc zeek_conn" ;;
esac
UNIT_FILE=/etc/systemd/system/$SERVICE.service

[ "$(id -u)" -eq 0 ] || die "Cần quyền root. Hãy chạy lại lệnh có chữ sudo."
command -v systemctl >/dev/null 2>&1 || die "Máy này không dùng systemd; chưa hỗ trợ cài dịch vụ tự động."

if [ "$UNINSTALL" -eq 1 ]; then
  step "Gỡ collector ($SERVICE)"
  systemctl disable --now "$SERVICE" 2>/dev/null || true
  rm -f "$UNIT_FILE"; systemctl daemon-reload
  rm -f "$CONF_FILE"
  rm -rf "$STATE_DIR"
  if ! ls /etc/systemd/system/aes-collector*.service >/dev/null 2>&1; then
    rm -rf "$APP_DIR" "$CONF_DIR"
    id "$SVC_USER" >/dev/null 2>&1 && userdel "$SVC_USER" 2>/dev/null || true
  fi
  ok "Đã gỡ dịch vụ $SERVICE."
  exit 0
fi

# Cập nhật: dùng lại URL/token cũ nếu không truyền.
if [ -f "$CONF_FILE" ]; then
  OLD_URL=$(sed -n 's/^AES_URL=//p' "$CONF_FILE"); OLD_TOKEN=$(sed -n 's/^AES_COLLECTOR_TOKEN=//p' "$CONF_FILE")
  URL=${URL:-$OLD_URL}; TOKEN=${TOKEN:-$OLD_TOKEN}
fi
[ -n "$URL" ] || die "Thiếu --url (địa chỉ máy chủ, ví dụ https://app.example.com)"
[ -n "$TOKEN" ] || [ -n "$CODE" ] || die "Thiếu mã cài đặt. Hãy sao chép lại lệnh từ trang Thu log liên tục."
case "$URL" in http://*|https://*) ;; *) die "--url phải bắt đầu bằng http:// hoặc https://" ;; esac

step "Kiểm tra Python"
PY=$(command -v python3 || true)
[ -n "$PY" ] || die "Chưa có python3. Ubuntu/Debian: sudo apt install -y python3"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Cần Python 3.10 trở lên (đang có $("$PY" -V 2>&1))"
PY=$(readlink -f "$PY")
ok "$("$PY" -V)"

if [ "$SOURCE" = "sshd_auth" ] && [ -z "$MODE" ]; then
  if command -v journalctl >/dev/null 2>&1 && [ -d /run/systemd/journal ]; then
    MODE=journald
  else
    MODE=file
  fi
fi
if [ "$SOURCE" = "sshd_auth" ] && [ "$MODE" = file ] && [ -z "$SYSLOG_FILE" ]; then
  for f in /var/log/auth.log /var/log/secure; do [ -f "$f" ] && SYSLOG_FILE=$f && break; done
  [ -n "$SYSLOG_FILE" ] || die "Không tìm thấy /var/log/auth.log hay /var/log/secure; dùng --log-file <đường dẫn>"
fi
if [ "$SOURCE" = "zeek_conn" ]; then
  [ -f "$ZEEK_LOG_FILE" ] || die "Không tìm thấy Zeek conn.log tại $ZEEK_LOG_FILE; dùng --zeek-log-file <đường dẫn>"
  ok "Nguồn log: Zeek conn.log ($ZEEK_LOG_FILE)"
else
  ok "Nguồn log: $MODE${SYSLOG_FILE:+ ($SYSLOG_FILE)}"
fi

step "Tạo tài khoản dịch vụ $SVC_USER"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
for g in systemd-journal adm zeek; do
  getent group "$g" >/dev/null && usermod -aG "$g" "$SVC_USER"
done
if [ "$SOURCE" = "zeek_conn" ]; then
  if ! runuser -u "$SVC_USER" -- test -r "$ZEEK_LOG_FILE"; then
    if command -v setfacl >/dev/null 2>&1; then
      setfacl -m "u:$SVC_USER:rx" "$(dirname "$ZEEK_LOG_FILE")" 2>/dev/null || true
      setfacl -d -m "u:$SVC_USER:rx" "$(dirname "$ZEEK_LOG_FILE")" 2>/dev/null || true
      setfacl -m "u:$SVC_USER:r" "$ZEEK_LOG_FILE" 2>/dev/null || true
    fi
    runuser -u "$SVC_USER" -- test -r "$ZEEK_LOG_FILE" || die "Tài khoản aes-collector không đọc được $ZEEK_LOG_FILE. Hãy cấp quyền đọc file conn.log và thư mục log Zeek."
  fi
fi
if [ "$SOURCE" = "sshd_auth" ] && [ "$MODE" = file ] && ! runuser -u "$SVC_USER" -- test -r "$SYSLOG_FILE"; then
  # vd. /var/log/secure (RHEL) chỉ root đọc được: cấp quyền đọc riêng cho user dịch vụ.
  command -v setfacl >/dev/null 2>&1 && setfacl -m "u:$SVC_USER:r" "$SYSLOG_FILE" \
    || die "Tài khoản $SVC_USER không đọc được $SYSLOG_FILE"
fi

if [ -z "$SRC_DIR" ]; then
  step "Tải mã agent từ máy chủ"
  TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
  "$PY" - "${URL%/}/api/collectors/agent.zip" "$TMP" <<'PYEOF' || die "Không tải được mã agent từ máy chủ. Kiểm tra --url và kết nối mạng."
import io, sys, urllib.request, zipfile
with urllib.request.urlopen(sys.argv[1], timeout=60) as r:
    zipfile.ZipFile(io.BytesIO(r.read())).extractall(sys.argv[2])
PYEOF
  SRC_DIR="$TMP/collector"
  [ -f "$SRC_DIR/agent.py" ] || die "Gói agent tải về không hợp lệ."
fi

step "Cài mã agent vào $APP_DIR"
systemctl stop "$SERVICE" 2>/dev/null || true
mkdir -p "$APP_DIR"
rm -rf "$APP_DIR/collector" "$APP_DIR/venv"     # venv: bản cài cũ (cần httpx)
mkdir -p "$APP_DIR/collector"
cp "$SRC_DIR"/*.py "$APP_DIR/collector/"
chmod -R a+rX "$APP_DIR"

step "Ghi cấu hình $CONF_FILE"
mkdir -p "$CONF_DIR" "$STATE_DIR"
umask 027
cat > "$CONF_FILE" <<EOF
# Do install.sh tạo. Sửa xong: sudo systemctl restart $SERVICE
AES_URL=${URL%/}
$( [ -n "$TOKEN" ] && echo "AES_COLLECTOR_TOKEN=$TOKEN" || echo "# AES_COLLECTOR_TOKEN do bước đăng ký máy ghi vào" )
AES_SOURCE=$SOURCE
AES_LINUX_MODE=$MODE
AES_SYSLOG_FILE=${SYSLOG_FILE:-/var/log/auth.log}
AES_ZEEK_LOG_FILE=$ZEEK_LOG_FILE
AES_STATE_DIR=$STATE_DIR
AES_BACKFILL=$BACKFILL
EOF
chown root:"$SVC_USER" "$CONF_FILE"; chmod 640 "$CONF_FILE"
chown -R "$SVC_USER":"$SVC_USER" "$STATE_DIR"; chmod 750 "$STATE_DIR"

if [ -n "$CODE" ]; then
  step "Đăng ký máy $(hostname) với máy chủ"
  (cd "$APP_DIR" && "$PY" -m collector.agent --config "$CONF_FILE" --enroll "$CODE") \
    || die "Không đăng ký được máy (xem lỗi ở trên)."
fi

step "Chạy thử một chu kỳ (kết nối máy chủ + đọc log)"
# cd vào APP_DIR để `-m collector` lấy bản vừa cài, không lấy bản ở thư mục hiện tại.
if ! (cd "$APP_DIR" && runuser -u "$SVC_USER" -- "$PY" -m collector.agent \
     --config "$CONF_FILE" --once 2>&1 | sed 's/^/    /'); then
  die "Chạy thử thất bại (xem lỗi ở trên). Kiểm tra URL, token và quyền đọc log."
fi

step "Đăng ký dịch vụ systemd"
cat > "$UNIT_FILE" <<EOF
[Unit]
Description=AI Event Search collector ($SOURCE)
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
SupplementaryGroups=$(for g in systemd-journal adm zeek; do getent group "$g" >/dev/null && printf '%s ' "$g"; done)
WorkingDirectory=$APP_DIR
ExecStart=$PY -m collector.agent --config $CONF_FILE
Restart=always
RestartSec=10
# Mã 2 = token bị thu hồi / cấu hình sai: không khởi động lại vô ích.
RestartPreventExitStatus=2
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$STATE_DIR

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now "$SERVICE" >/dev/null
sleep 2
systemctl is-active --quiet "$SERVICE" || die "Dịch vụ không chạy. Xem: journalctl -u $SERVICE -n 50"

echo
ok "Đã cài xong. Agent chạy nền và tự khởi động cùng máy — bạn có thể đóng Terminal."
echo "   Xem trạng thái trên trang Thu log liên tục, hoặc: systemctl status $SERVICE"
echo "   Xem log agent:  journalctl -u $SERVICE -f"
echo "   Gỡ cài: chạy lại lệnh cài, thay phần sau 'bash -s --' bằng --uninstall"
}

main "$@" </dev/null
