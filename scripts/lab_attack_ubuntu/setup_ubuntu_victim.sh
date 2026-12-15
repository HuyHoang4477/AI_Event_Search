#!/usr/bin/env bash
# ==========================================================================
# AI Event Search — Script chuẩn bị & dọn dẹp máy nạn nhân Ubuntu (VMware & WSL2)
#
# Hỗ trợ đồng thời:
#   - Ubuntu 22.04 / 24.04 trên VMware (NAT hoặc Bridged)
#   - Ubuntu 22.04 / 24.04 trên WSL2 (NAT hoặc Mirrored)
#
# Các thành phần thiết lập (an toàn, cô lập, gỡ sạch được bằng --cleanup):
#   1. 6 tài khoản lab KHÔNG có quyền sudo:
#        lab_victim, lab_target, lab_alice, lab_bob, lab_carol, lab_burst
#   2. Cấu hình OpenSSH cô lập tại /etc/ssh/sshd_config.d/99-aes-lab.conf
#      (LogLevel VERBOSE, chỉ bật PubkeyAuthentication trong Match User lab_*,
#      tắt PasswordAuthentication)
#   3. Cài đặt & triển khai Zeek (zeek-lts) trên card mạng mặc định kèm
#      `redef ignore_checksums = T;` (khắc phục rớt gói do checksum offload
#      trên card ảo VMware ens33 và WSL2 eth0) + cài gói `acl` (setfacl)
#   4. Gắn 24 IP đích phụ 10.250.46.10-33/24 trên card mạng mặc định để
#      kịch bản T1046 quét nhiều host (many_hosts_short_time) sinh flow thật
#   5. Chạy dịch vụ Web Auth thật (aes-lab-web.service, cổng 8080) trả
#      HTTP 200/401/429 và ghi Apache Combined Log tại /var/log/aes-lab-web/access.log
#      khớp 100% mappings/sources/apache_access.yaml
#
# Cách dùng:
#   sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --aes-url http://<WINDOWS_IP>:8000
#   sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --cleanup
# ==========================================================================
set -euo pipefail

LAB_PASS="LabVictim@2026!"
AUTHORIZED_PUBKEY=""
AES_URL=""
WEB_PORT=8080
ENABLE_UFW=0
ENABLE_MULTI_DST=1
SKIP_ZEEK=0
CLEANUP=0

LAB_USERS=(lab_victim lab_target lab_alice lab_bob lab_carol lab_burst)
MULTI_DST_PREFIX="10.250.46"
MULTI_DST_START=10
MULTI_DST_END=33

SSHD_CONF_FILE="/etc/ssh/sshd_config.d/99-aes-lab.conf"
ZEEK_LOCAL_FILE="/opt/zeek/share/zeek/site/local.zeek"
WEB_DIR="/opt/aes-lab-web"
WEB_LOG_DIR="/var/log/aes-lab-web"
WEB_LOG_FILE="${WEB_LOG_DIR}/access.log"
WEB_UNIT="/etc/systemd/system/aes-lab-web.service"

ok()   { printf '\033[32m[OK]\033[0m %s\n' "$*"; }
info() { printf '\033[36m[INFO]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[WARN]\033[0m %s\n' "$*"; }
die()  { printf '\033[31m[ERR]\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Sử dụng:
  sudo bash setup_ubuntu_victim.sh [tuỳ chọn]

Tuỳ chọn:
  --aes-url URL        Địa chỉ AES Backend để kiểm tra kết nối /health (vd: http://192.168.100.10:8000)
  --lab-pass PASS      Mật khẩu cho Web Auth lab (mặc định: LabVictim@2026!)
  --pubkey-file FILE   File public key SSH (.pub) để cài cho 6 tài khoản lab_* (khuyến nghị thay cho mật khẩu)
  --web-port PORT      Cổng dịch vụ Web Auth lab (mặc định: 8080)
  --enable-ufw         Bật UFW chặn chiều vào trừ SSH/Web (chỉ áp dụng trên VMware, bỏ qua trên WSL2)
  --no-multi-dst       Không gắn 24 IP đích phụ 10.250.46.10-33/24 trên card mạng
  --skip-zeek          Bỏ qua bước cài Zeek (nếu đã cài sẵn zeek-lts)
  --cleanup            Gỡ sạch toàn bộ tài khoản lab_*, dịch vụ web, config SSH, IP phụ và cấu hình lab
  -h, --help           Hiện trợ giúp này
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --aes-url)       AES_URL="${2:-}"; shift 2 ;;
    --lab-pass)      LAB_PASS="${2:-}"; shift 2 ;;
    --pubkey-file)   AUTHORIZED_PUBKEY="${2:-}"; shift 2 ;;
    --web-port)      WEB_PORT="${2:-8080}"; shift 2 ;;
    --enable-ufw)    ENABLE_UFW=1; shift ;;
    --no-multi-dst)  ENABLE_MULTI_DST=0; shift ;;
    --skip-zeek)     SKIP_ZEEK=1; shift ;;
    --cleanup)       CLEANUP=1; shift ;;
    -h|--help)       usage; exit 0 ;;
    *)               die "Tham số không hợp lệ: $1 (xem --help)" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "Cần chạy bằng quyền root (thêm sudo trước lệnh)."

detect_env() {
  if grep -qiE '(microsoft|wsl)' /proc/version 2>/dev/null || [ -n "${WSL_DISTRO_NAME:-}" ]; then
    echo "wsl2"
  else
    echo "vmware"
  fi
}

detect_default_iface() {
  local iface
  iface="$(ip route 2>/dev/null | awk '/^default/ {print $5; exit}')"
  if [ -z "$iface" ]; then
    iface="$(ip -o link show up 2>/dev/null | awk -F': ' '$2 !~ /^(lo|docker|br-|veth)/ {print $2; exit}')"
  fi
  echo "$iface"
}

detect_primary_ip() {
  local iface="$1"
  ip -4 -o addr show dev "$iface" scope global 2>/dev/null \
    | awk '{split($4,a,"/"); print a[1]}' \
    | grep -v "^${MULTI_DST_PREFIX}\." \
    | head -n 1 || true
}

detect_gateway_ip() {
  ip route 2>/dev/null | awk '/^default/ {print $3; exit}' || true
}

reload_sshd() {
  if command -v sshd >/dev/null 2>&1; then
    sshd -t || die "Cấu hình OpenSSH lỗi cú pháp; dừng để không làm mất kết nối SSH."
  fi
  if [ -d /run/systemd/system ]; then
    systemctl reload ssh 2>/dev/null \
      || systemctl restart ssh 2>/dev/null \
      || systemctl reload sshd 2>/dev/null \
      || systemctl restart sshd 2>/dev/null \
      || systemctl restart ssh.socket 2>/dev/null \
      || true
  else
    service ssh restart 2>/dev/null || true
  fi
}

ensure_wsl_systemd() {
  if [ "$ENV_TYPE" != "wsl2" ]; then
    return 0
  fi
  if [ -d /run/systemd/system ]; then
    ok "WSL2 đang chạy với systemd (PID 1 = systemd)."
    return 0
  fi

  warn "WSL2 hiện CHƯA bật systemd — aes-collector và aes-collector-zeek cần systemd để chạy dịch vụ nền."
  local wsl_conf="/etc/wsl.conf"
  touch "$wsl_conf"
  if grep -qE '^\s*systemd\s*=' "$wsl_conf"; then
    sed -i -E 's/^\s*systemd\s*=.*/systemd=true/' "$wsl_conf"
  elif grep -qE '^\s*\[boot\]\s*$' "$wsl_conf"; then
    sed -i '/^\s*\[boot\]\s*$/a systemd=true' "$wsl_conf"
  else
    printf '\n[boot]\nsystemd=true\n' >> "$wsl_conf"
  fi
  ok "Đã bật systemd=true trong ${wsl_conf}."
  cat <<'EOF'

========================================================================
[HÀNH ĐỘNG BẮT BUỘC TRÊN WINDOWS POWERSHELL]
  1. Chạy lệnh sau trên PowerShell để khởi động lại WSL2 với systemd:
       wsl --shutdown
  2. Mở lại cửa sổ Ubuntu WSL2 và chạy lại lệnh setup này một lần nữa.
========================================================================
EOF
  exit 0
}

remove_multi_dst_ips() {
  local iface="$1"
  [ -n "$iface" ] || return 0
  local removed=0
  for octet in $(seq "$MULTI_DST_START" "$MULTI_DST_END"); do
    if ip -4 addr show dev "$iface" | grep -q " ${MULTI_DST_PREFIX}.${octet}/"; then
      ip addr del "${MULTI_DST_PREFIX}.${octet}/24" dev "$iface" 2>/dev/null || true
      removed=$((removed + 1))
    fi
  done
  if [ "$removed" -gt 0 ]; then
    ok "Đã gỡ ${removed} IP đích phụ (${MULTI_DST_PREFIX}.${MULTI_DST_START}-${MULTI_DST_END}) khỏi ${iface}."
  fi
}

do_cleanup() {
  local iface
  iface="$(detect_default_iface)"
  info "Bắt đầu dọn dẹp môi trường lab AES trên ${ENV_TYPE} (card: ${iface:-unknown})..."

  # 1. Gỡ dịch vụ Web Auth lab
  if [ -d /run/systemd/system ]; then
    systemctl disable --now aes-lab-web.service 2>/dev/null || true
  fi
  rm -f "$WEB_UNIT"
  [ -d /run/systemd/system ] && systemctl daemon-reload 2>/dev/null || true
  rm -rf "$WEB_DIR" "$WEB_LOG_DIR"
  ok "Đã gỡ dịch vụ aes-lab-web và thư mục log web lab."

  # 2. Gỡ cấu hình SSH lab & reload sshd
  if [ -f "$SSHD_CONF_FILE" ]; then
    rm -f "$SSHD_CONF_FILE"
    reload_sshd
    ok "Đã gỡ ${SSHD_CONF_FILE} và nạp lại OpenSSH."
  fi

  # 3. Xoá 6 tài khoản lab_* không có quyền sudo
  for u in "${LAB_USERS[@]}"; do
    if id "$u" >/dev/null 2>&1; then
      pkill -u "$u" 2>/dev/null || true
      userdel -r "$u" 2>/dev/null || userdel "$u" 2>/dev/null || true
      ok "Đã xoá tài khoản lab: ${u}"
    fi
  done

  # 4. Gỡ 24 IP đích phụ trên card mạng
  remove_multi_dst_ips "$iface"

  # 5. Gỡ khối ignore_checksums do lab thêm vào local.zeek (nếu có)
  if [ -f "$ZEEK_LOCAL_FILE" ] && grep -q "# BEGIN AES-LAB-ZEEK" "$ZEEK_LOCAL_FILE"; then
    sed -i '/# BEGIN AES-LAB-ZEEK/,/# END AES-LAB-ZEEK/d' "$ZEEK_LOCAL_FILE"
    if [ -x /opt/zeek/bin/zeekctl ]; then
      /opt/zeek/bin/zeekctl deploy >/dev/null 2>&1 || true
    fi
    ok "Đã gỡ cấu hình lab trong ${ZEEK_LOCAL_FILE}."
  fi

  ok "Hoàn tất dọn dẹp môi trường lab Ubuntu!"
  exit 0
}

ENV_TYPE="$(detect_env)"
if [ "$CLEANUP" -eq 1 ]; then
  do_cleanup
fi

info "Môi trường phát hiện: ${ENV_TYPE} | Hostname: $(hostname)"
ensure_wsl_systemd

IFACE="$(detect_default_iface)"
[ -n "$IFACE" ] || die "Không dò được card mạng mặc định."
PRIMARY_IP="$(detect_primary_ip "$IFACE")"
GATEWAY_IP="$(detect_gateway_ip)"
info "Card mạng mặc định: ${IFACE} | IP chính: ${PRIMARY_IP:-chưa có} | Gateway: ${GATEWAY_IP:-chưa có}"

# ── 1. Cài các gói nền thiết yếu ──────────────────────────────────────────
info "Cài gói nền: openssh-server, curl, acl (setfacl), gnupg, ca-certificates, python3..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq openssh-server curl acl gnupg ca-certificates python3 lsb-release >/dev/null
ok "Đã cài đặt các gói nền."

# ── 2. Tạo 6 tài khoản lab KHÔNG có quyền sudo & cô lập OpenSSH ──────────
info "Tạo 6 tài khoản lab không có quyền sudo (${LAB_USERS[*]})..."
for u in "${LAB_USERS[@]}"; do
  if ! id "$u" >/dev/null 2>&1; then
    useradd -m -s /bin/bash "$u"
  fi
  # Đặt shadow hash '*' (tắt đăng nhập bằng mật khẩu nhưng vẫn cho phép SSH publickey)
  usermod -p '*' "$u"
  # Bảo đảm tuyệt đối không nằm trong nhóm sudo/admin
  gpasswd -d "$u" sudo 2>/dev/null || true
  if [ -n "$AUTHORIZED_PUBKEY" ] && [ -f "$AUTHORIZED_PUBKEY" ]; then
    home_dir="$(eval echo "~${u}")"
    mkdir -p "${home_dir}/.ssh"
    cp "$AUTHORIZED_PUBKEY" "${home_dir}/.ssh/authorized_keys"
    chown -R "${u}:${u}" "${home_dir}/.ssh"
    chmod 700 "${home_dir}/.ssh"
    chmod 600 "${home_dir}/.ssh/authorized_keys"
  fi
done
if [ -n "$AUTHORIZED_PUBKEY" ] && [ -f "$AUTHORIZED_PUBKEY" ]; then
  ok "Đã tạo/cập nhật 6 tài khoản lab (không có sudo) và cài SSH public key từ ${AUTHORIZED_PUBKEY}."
else
  warn "Đã tạo 6 tài khoản lab nhưng chưa truyền --pubkey-file <.pub>; các kịch bản T1078 cần cài SSH public key cho lab_*."
fi

mkdir -p /etc/ssh/sshd_config.d
cat > "$SSHD_CONF_FILE" <<'EOF'
# Cấu hình cô lập cho AI Event Search Lab — tự gỡ bằng setup_ubuntu_victim.sh --cleanup
LogLevel VERBOSE
MaxStartups 30:30:100
Match User lab_*
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    PubkeyAuthentication yes
    MaxAuthTries 3
EOF
systemctl enable --now ssh 2>/dev/null || systemctl enable --now ssh.socket 2>/dev/null || true
reload_sshd
ok "Đã cấu hình OpenSSH cô lập cho Match User lab_* và kiểm tra sshd -t thành công."

# ── 3. Cài đặt & triển khai Zeek (zeek-lts) với ignore_checksums = T ──────
if [ "$SKIP_ZEEK" -eq 0 ]; then
  UBU_VER="$(lsb_release -rs)"
  if [ ! -x /opt/zeek/bin/zeekctl ]; then
    info "Đang cài zeek-lts cho Ubuntu ${UBU_VER}..."
    echo "deb http://download.opensuse.org/repositories/security:/zeek/xUbuntu_${UBU_VER}/ /" \
      > /etc/apt/sources.list.d/security:zeek.list
    curl -fsSL "https://download.opensuse.org/repositories/security:/zeek/xUbuntu_${UBU_VER}/Release.key" \
      | gpg --dearmor --yes > /etc/apt/trusted.gpg.d/security_zeek.gpg
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zeek-lts >/dev/null
    ok "Đã cài zeek-lts."
  else
    ok "Zeek đã được cài sẵn tại /opt/zeek."
  fi

  if [ -f /opt/zeek/etc/node.cfg ]; then
    sed -i "s/^interface=.*/interface=${IFACE}/" /opt/zeek/etc/node.cfg
  fi

  # Bắt buộc cho card ảo VMware (ens33) & WSL2 (eth0) để tránh Zeek rớt gói do TX/RX checksum offload
  if [ -f "$ZEEK_LOCAL_FILE" ] && ! grep -q "# BEGIN AES-LAB-ZEEK" "$ZEEK_LOCAL_FILE"; then
    cat >> "$ZEEK_LOCAL_FILE" <<'EOF'

# BEGIN AES-LAB-ZEEK
redef ignore_checksums = T;
# END AES-LAB-ZEEK
EOF
  fi

  /opt/zeek/bin/zeekctl deploy >/dev/null
  curl -sI --max-time 3 https://example.com >/dev/null 2>&1 || true
  sleep 2
  if [ -f /opt/zeek/logs/current/conn.log ]; then
    ok "Zeek đang chạy trên ${IFACE} và đã tạo /opt/zeek/logs/current/conn.log."
  else
    warn "Zeek đã deploy nhưng chưa thấy /opt/zeek/logs/current/conn.log (sẽ tự tạo khi có kết nối mạng đầu tiên)."
  fi
fi

# ── 4. Gắn 24 IP đích phụ cho kịch bản T1046 quét nhiều host ─────────────
if [ "$ENABLE_MULTI_DST" -eq 1 ]; then
  added=0
  for octet in $(seq "$MULTI_DST_START" "$MULTI_DST_END"); do
    if ! ip -4 addr show dev "$IFACE" | grep -q " ${MULTI_DST_PREFIX}.${octet}/"; then
      ip addr add "${MULTI_DST_PREFIX}.${octet}/24" dev "$IFACE" 2>/dev/null || true
      added=$((added + 1))
    fi
  done
  ok "Đã gắn 24 IP đích phụ (${MULTI_DST_PREFIX}.${MULTI_DST_START}-${MULTI_DST_END}/24, mới thêm ${added}) lên ${IFACE}."
fi

# ── 5. Triển khai dịch vụ Web Auth thật (Apache Combined Log) ─────────────
mkdir -p "$WEB_DIR" "$WEB_LOG_DIR"
cat > "${WEB_DIR}/server.py" <<'PYEOF'
#!/usr/bin/env python3
"""Minimal lab Web Authentication HTTP server emitting Apache Combined Log lines."""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

LAB_USERS = {"lab_victim", "lab_target", "lab_alice", "lab_bob", "lab_carol", "lab_burst"}
LAB_PASS = os.environ.get("AES_LAB_PASS", "LabVictim@2026!")
LOG_PATH = pathlib.Path(os.environ.get("AES_LAB_WEB_LOG", "/var/log/aes-lab-web/access.log"))
PORT = int(os.environ.get("AES_LAB_WEB_PORT", "8080"))
_MONTHS = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LOCK = threading.Lock()


def apache_timestamp(now: dt.datetime | None = None) -> str:
    t = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
    return f"{t.day:02d}/{_MONTHS[t.month]}/{t.year:04d}:{t.hour:02d}:{t.minute:02d}:{t.second:02d} +0000"


def format_apache_combined(
    client_ip: str,
    remote_user: str,
    method: str,
    path: str,
    status: int,
    size: int,
    referer: str,
    user_agent: str,
    now: dt.datetime | None = None,
) -> str:
    ru = remote_user or "-"
    ref = (referer or "-").replace('"', "")
    ua = (user_agent or "-").replace('"', "")
    return f'{client_ip} - {ru} [{apache_timestamp(now)}] "{method} {path} HTTP/1.1" {status} {size} "{ref}" "{ua}"'


def append_log(line: str) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with LOG_PATH.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
            fh.flush()


class LabWebHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _emit(self, status: int, body: bytes, remote_user: str = "-", logged_path: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        line = format_apache_combined(
            client_ip=self.client_address[0],
            remote_user=remote_user,
            method=self.command,
            path=logged_path or self.path,
            status=status,
            size=len(body),
            referer=self.headers.get("Referer", "http://aes-lab-web/login"),
            user_agent=self.headers.get("User-Agent", "curl/8.7.1"),
        )
        append_log(line)

    def do_GET(self) -> None:  # noqa: N802
        self._emit(200, b'{"status":"ok","service":"aes-lab-web"}\n')

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/auth/login":
            self._emit(404, b'{"error":"not_found"}\n')
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(min(length, 4096)) if length > 0 else b""
        user = ""
        password = ""
        try:
            payload = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
            if isinstance(payload, dict):
                user = str(payload.get("user") or "").strip()
                password = str(payload.get("password") or "")
        except json.JSONDecodeError:
            pass
        if not user:
            qs = parse_qs(parsed.query)
            user = str((qs.get("user") or [""])[0]).strip()
        logged_path = f"/api/auth/login?user={user}" if user else "/api/auth/login"
        if user in LAB_USERS and password == LAB_PASS:
            self._emit(200, b'{"authenticated":true}\n', remote_user=user, logged_path=logged_path)
        else:
            status = 429 if self.headers.get("X-Lab-RateLimit") == "1" else 401
            self._emit(status, b'{"authenticated":false,"error":"invalid_credentials"}\n', logged_path=logged_path)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), LabWebHandler)
    server.serve_forever()
PYEOF
chmod 755 "${WEB_DIR}/server.py"

cat > "$WEB_UNIT" <<EOF
[Unit]
Description=AI Event Search Lab Web Auth Server (Apache Combined Log)
After=network-online.target

[Service]
Type=simple
Environment=AES_LAB_PASS=${LAB_PASS}
Environment=AES_LAB_WEB_PORT=${WEB_PORT}
Environment=AES_LAB_WEB_LOG=${WEB_LOG_FILE}
ExecStart=/usr/bin/python3 ${WEB_DIR}/server.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now aes-lab-web.service
sleep 1
if curl -fsS --max-time 3 "http://127.0.0.1:${WEB_PORT}/" >/dev/null 2>&1; then
  ok "Dịch vụ Web Auth lab đang chạy trên cổng ${WEB_PORT} (log: ${WEB_LOG_FILE})."
else
  warn "Dịch vụ aes-lab-web.service chưa phản hồi trên cổng ${WEB_PORT}; kiểm tra: journalctl -u aes-lab-web -n 20"
fi

# ── 6. UFW tuỳ chọn (chỉ áp dụng trên VMware, tự bỏ qua trên WSL2) ────────
if [ "$ENABLE_UFW" -eq 1 ]; then
  if [ "$ENV_TYPE" = "wsl2" ]; then
    warn "Bỏ qua --enable-ufw trên WSL2 (cổng đóng đã tự trả TCP RST -> Zeek ghi REJ, T1046 ML vẫn đạt ~1.00)."
  elif command -v ufw >/dev/null 2>&1; then
    ufw default deny incoming >/dev/null
    ufw allow 22/tcp >/dev/null
    ufw allow "${WEB_PORT}/tcp" >/dev/null
    ufw --force enable >/dev/null
    ok "Đã bật UFW (mở 22/tcp, ${WEB_PORT}/tcp; các cổng khác DROP -> Zeek ghi S0)."
  else
    warn "Chưa cài ufw; bỏ qua --enable-ufw (Zeek vẫn ghi REJ khi quét cổng đóng)."
  fi
fi

# ── 7. Kiểm tra kết nối tới AES Backend (:8000) ───────────────────────────
CANDIDATE_URLS=()
[ -n "$AES_URL" ] && CANDIDATE_URLS+=("${AES_URL%/}")
if [ "$ENV_TYPE" = "wsl2" ]; then
  CANDIDATE_URLS+=("http://127.0.0.1:8000")
fi
[ -n "$GATEWAY_IP" ] && CANDIDATE_URLS+=("http://${GATEWAY_IP}:8000")

WORKING_AES_URL=""
for url in "${CANDIDATE_URLS[@]}"; do
  if curl -fsS --max-time 3 "${url}/health" >/dev/null 2>&1; then
    WORKING_AES_URL="$url"
    ok "Kết nối thành công tới AES Backend: ${url}/health"
    break
  fi
done

if [ -z "$WORKING_AES_URL" ]; then
  warn "Chưa kết nối được tới AES Backend :8000 từ máy này (${CANDIDATE_URLS[*]:-chưa truyền --aes-url})."
  warn "Kiểm tra Docker backend đang chạy và mở Windows Firewall cổng 8000:"
  warn '  New-NetFirewallRule -DisplayName "AES Backend 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Profile Private -Action Allow'
fi

cat <<EOF

========================================================================
[HOÀN TẤT CHUẨN BỊ MÁY NẠN NHÂN UBUNTU (${ENV_TYPE^^})]
  • IP mục tiêu (--target) : ${PRIMARY_IP:-<chạy hostname -I>}
  • Card mạng Zeek         : ${IFACE}
  • Zeek conn.log          : /opt/zeek/logs/current/conn.log
  • Web Auth Log           : ${WEB_LOG_FILE} (cổng ${WEB_PORT})
  • 6 tài khoản lab        : ${LAB_USERS[*]} (không có sudo)
  • IP đích phụ T1046      : ${MULTI_DST_PREFIX}.${MULTI_DST_START}-${MULTI_DST_END} ($([ "$ENABLE_MULTI_DST" -eq 1 ] && echo "ĐÃ BẬT" || echo "TẮT"))
  • AES Backend URL thông  : ${WORKING_AES_URL:-<nhập IP máy Windows chạy AES:8000>}

Bước tiếp theo:
  1. Mở UI AES -> Thu log liên tục (/collectors) với URL: ${WORKING_AES_URL:-http://<WINDOWS_IP>:8000}
  2. Cài song song 2 collector trên máy này:
       - Linux (Auth)  -> dịch vụ aes-collector (sshd_auth)
       - Zeek (Linux)  -> dịch vụ aes-collector-zeek (zeek_conn)
  3. Chạy kiểm thử telemetry thật từ Windows Host (PowerShell Admin) hoặc WSL2:
       python scripts/lab_attack_ubuntu/run_ubuntu_lab_attack.py --target ${PRIMARY_IP:-<UBUNTU_IP>} --authorized-key ./lab_test_key --multi-ip
  4. Dọn sạch sau khi demo:
       sudo bash scripts/lab_attack_ubuntu/setup_ubuntu_victim.sh --cleanup
========================================================================
EOF
