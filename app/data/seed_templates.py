"""Nạp các mẫu quy tắc ánh xạ dựng sẵn.

    uv run python -m app.data.seed_templates

Bốn nguồn đang chạy trong hệ thống (mappings/sources/), mười lăm mẫu thiết bị /
dịch vụ phổ biến (mappings/templates/), cộng một mẫu TRỐNG có chú thích đầy đủ.

Vì sao cần: một màn hình trống kèm ô nhập YAML thì không ai biết bắt đầu từ
đâu. Nhưng một mẫu **đang chạy thật** thì vừa là tài liệu vừa là bằng chứng —
người dùng sao chép, đổi vài dòng, và có ngay quy tắc cho nguồn của mình.

Chạy lại bao nhiêu lần cũng được: mẫu dựng sẵn ghi đè theo `template_key`.
"""

from __future__ import annotations

import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
MAPPINGS = REPO / "mappings" / "sources"

MO_TA = {
    "sshd_auth": ("Đăng nhập SSH Linux (auth.log)",
                  "Dạng syslog BSD. Dùng được cho MỌI máy Linux — định dạng "
                  "auth.log giống nhau, chỉ khác nội dung. Thêm máy thứ 51 "
                  "không phải viết quy tắc mới."),
    "apache_access": ("Apache access log",
                      "Có HAI mẫu regex thử lần lượt: 'combined' và 'common' "
                      "(server cũ thiếu referer + user-agent). Đây là cách xử "
                      "lý cùng loại log nhưng khác định dạng giữa các máy."),
    "winsec_logon": ("Windows Security 4624/4625",
                     "Nguồn JSONL — không cần regex vì trường đã có sẵn tên. "
                     "Ví dụ tốt nhất để xem cách dùng `lookup` đổi mã sự kiện "
                     "thành kết quả (4625 -> failure, 4624 -> success)."),
    # ── Thiết bị phổ biến (mappings/templates/) — kiểm trên log thật của
    #    bộ test elastic/integrations ─────────────────────────────────────
    "fortigate": ("Fortinet FortiGate",
                  "Syslog key=value, FortiOS 5→7. Tự đọc eventtime (nano giây) "
                  "hoặc date+time+tz. Traffic, UTM (IPS, webfilter), VPN, đăng "
                  "nhập quản trị. Bóc được 98,6% log thật."),
    "cisco_asa": ("Cisco ASA / FTD",
                  "Syslog %ASA-x-xxxxxx. Bóc IP/cổng cho các mã chặn, kết nối, "
                  "AAA, đăng nhập, URL — đúng CHIỀU kết nối outbound. Bóc được "
                  "99,2% log thật."),
    "sysmon": ("Microsoft Sysmon (JSON)",
               "Winlogbeat hoặc NXLog. Tiến trình, kết nối mạng (cả IPv6), DNS, "
               "file, registry; tách SHA256 từ Hashes. Bóc được 100% log thật."),
    "aws_cloudtrail": ("AWS CloudTrail",
                       "JSON từ S3 ({\"Records\": [...]}) hoặc JSONL. Đăng nhập "
                       "console, AssumeRole, tạo user/khoá, StopLogging."),
    "windows_security": ("Windows Security (JSON / XML / .evtx)",
                         "Một mẫu cho Winlogbeat, NXLog, Event Viewer XML và file "
                         ".evtx. Đăng nhập 4624/4625 (kèm lý do hỏng), Kerberos, "
                         "khoá tài khoản, thêm vào nhóm admin, tạo tiến trình, "
                         "tác vụ lịch, xoá nhật ký 1102. Bóc 97,4% log thật."),
    "suricata_eve": ("Suricata EVE JSON",
                     "alert, dns, http, tls, flow, fileinfo trong cùng eve.json. "
                     "Severity 1 = cao. Bóc 100% log thật."),
    "zeek_json": ("Zeek JSON (conn / dns / http)",
                  "Tự nhận loại log khi file không có _path. conn_state S0/REJ "
                  "để phát hiện quét cổng. Bóc 100% log thật."),
    "zeek_conn": ("Zeek conn.log (TSV)",
                  "Nguồn collector network cho MVP; ánh xạ native TSV, IP/cổng, "
                  "protocol, trạng thái, duration, bytes và packets."),
    "win_network": ("Kết nối mạng Windows (WFP 5156/5157)",
                    "Nguồn collector network cho Windows từ Security Event ID 5156/5157; "
                    "ánh xạ IP/cổng, protocol, hướng kết nối, tiến trình và trạng thái allowed/blocked."),
    "paloalto": ("Palo Alto PAN-OS (syslog CSV)",
                 "TRAFFIC, THREAT, GLOBALPROTECT, AUTHENTICATION, CONFIG, audit "
                 "Panorama — mỗi loại một bố cục cột. Bóc 100% log thật."),
    "linux_auditd": ("Linux auditd (audit.log)",
                     "Đăng nhập, PAM, tạo user/nhóm, SYSCALL/EXECVE, đổi cấu hình "
                     "audit. Đọc cả bản enriched. Đúng 100% so với Elastic."),
    "iis_w3c": ("Microsoft IIS / Exchange (W3C)",
                "Một regex phủ mọi bố cục cột (IIS luôn ghi theo thứ tự W3C); bỏ "
                "dòng #Fields. Đúng 100% so với Elastic."),
    "nginx_access": ("Nginx access log",
                     "combined + X-Forwarded-For; source.ip là IP công cộng đầu "
                     "tiên trong chuỗi proxy. Đúng 100% so với Elastic."),
    "entra_signin": ("Microsoft Entra ID (Azure AD) sign-in",
                     "Event Hub hoặc Graph API. Mã AADSTS -> lý do hỏng "
                     "(50126 sai mật khẩu, 50034 không có user). Đúng 100%."),
    "o365_audit": ("Microsoft 365 Unified Audit Log",
                   "Azure AD, Exchange, SharePoint/OneDrive. ClientIP kèm cổng, "
                   "User-Agent trong ExtendedProperties. Đúng 99,8%."),
    "okta_system": ("Okta System Log",
                    "Phiên, xác thực, MFA, thay đổi user/nhóm/chính sách. "
                    "Đúng 100% so với Elastic."),
    "k8s_audit": ("Kubernetes audit log",
                  "kube-apiserver, AKS (properties.log), GKE (protoPayload). "
                  "exec vào pod, đọc secret, tạo ClusterRoleBinding."),
    "pfsense_fw": ("Tường lửa pfSense (syslog + key=value)",
                   "Nguồn do KHÁCH HÀNG tự nạp, hệ thống chưa từng thấy trước "
                   "đó. Ánh xạ được 11/14 trường mà không sửa dòng Python "
                   "nào. Ví dụ điển hình cho 'log lạ thì làm thế nào'."),
}

MAU_TRONG = """\
# ─────────────────────────────────────────────────────────────────────
# MẪU TRỐNG — chép file này rồi điền vào.
#
# Quy tắc ánh xạ trả lời đúng một câu hỏi: "trường trong log của bạn
# tương ứng với cột nào trong bộ cột chuẩn?"
#
# Trường nào KHÔNG ánh xạ cũng không mất: nó tự rơi vào `extra_fields`,
# vẫn truy vấn được, chỉ chậm hơn cột thật.
# ─────────────────────────────────────────────────────────────────────

id: doi_ten_nguon_cua_ban        # chỉ chữ thường, số, gạch dưới
version: 1
display_name: "Mô tả ngắn cho người đọc"

observer:
  vendor: "Tên hãng"
  product: "Tên sản phẩm"
  type: endpoint                 # endpoint | network | firewall | ids | webserver

# ── BƯỚC 1: bóc dòng log thành các trường thô ───────────────────────
parse:
  format: text                   # text | jsonl | csv | tsv
  patterns:
    # Mỗi mẫu là một regex có ĐẶT TÊN NHÓM: (?P<ten>...)
    # Thử lần lượt từ trên xuống, dùng mẫu đầu tiên khớp.
    #
    # LƯU Ý: regex NHIỀU DÒNG được biên dịch ở chế độ VERBOSE, nên mọi
    # dấu cách bị bỏ qua — dùng `\\s` hoặc `[ ]` thay cho dấu cách.
    # Regex MỘT dòng thì dấu cách có nghĩa bình thường.
    - name: mau_chinh
      regex: '^(?P<ts>\\S+) (?P<host>\\S+) (?P<rest>.*)$'
  on_no_match: keep_unparsed     # giữ lại dòng không khớp để kiểm tra

# ── BƯỚC 2: trường thô -> cột chuẩn ─────────────────────────────────
map:
  # BẮT BUỘC. Thiếu nó thì không nạp được: timestamp là khoá phân vùng.
  # `parse:` tự kéo theo type datetime.
  timestamp: {from: ts, parse: iso8601}
  # iso8601 | syslog_bsd | epoch | epoch_ms | apache_clf

  host_name: {from: host, transform: lower}

  # Giá trị cố định cho mọi dòng của nguồn này.
  event_category: {const: authentication}

  # Đổi giá trị theo bảng tra.
  # event_outcome:
  #   from: result
  #   lookup: {fail: failure, ok: success}
  #   default: unknown

  # Nhiều nhánh if/else. Viết dạng ngắn hoặc dạng đầy đủ đều được:
  # auth_failure_reason:
  #   rules:
  #     - when: "reason == 'no_such_user'"
  #       then: unknown_user
  #     - when: {field: reason, op: eq, value: bad_pw}
  #       then: bad_password
  #     - else: ''

  # Giữ nguyên dòng gốc để người đọc xem chi tiết.
  message: {from: _raw}

# ── BƯỚC 3: trường chưa dùng đi đâu ─────────────────────────────────
extra_fields: {mode: rest, prefix: "nguon_cua_ban."}

# ── BƯỚC 4: mã sự kiện, để nạp lại không bị trùng ───────────────────
# Băm từ NỘI DUNG, nên cùng một dòng log luôn ra cùng một mã.
event_id:
  strategy: hash
  fields: [timestamp, host_name, user_name, source_ip, event_action]

# ── BƯỚC 5: kiểm chất lượng sau mỗi lần nạp ─────────────────────────
# severity: error  -> không đạt thì CHẶN, không nạp
# severity: warn   -> chỉ cảnh báo
quality:
  - {check: parse_rate, threshold: 0.95, severity: error}
  - {check: not_null, column: timestamp, threshold: 1.0, severity: error}
  # - {check: fill_rate, column: user_name, threshold: 0.9, severity: warn}
"""


def main() -> int:
    sys.path.insert(0, str(REPO))
    from app.db.engine import connection

    mau = [("mau_trong", "① Mẫu trống có hướng dẫn",
            "Bắt đầu từ đây nếu nguồn của bạn chưa giống mẫu nào. Mọi bước "
            "đều có chú thích.", MAU_TRONG)]

    from app.data.mapping.templates import template_files

    for f in template_files():
        ten, mo_ta = MO_TA.get(f.stem, (f.stem, "Quy tắc đang chạy thật."))
        mau.append((f.stem, ten, mo_ta, f.read_text(encoding="utf-8")))

    with connection() as conn:
        for key, ten, mo_ta, yaml_text in mau:
            conn.execute(
                """
                INSERT INTO mapping_templates
                    (tenant_id, template_key, name, description,
                     yaml_content, builtin)
                VALUES (NULL, %s, %s, %s, %s, true)
                ON CONFLICT (template_key) WHERE tenant_id IS NULL
                DO UPDATE SET name = EXCLUDED.name,
                              description = EXCLUDED.description,
                              yaml_content = EXCLUDED.yaml_content,
                              updated_at = now()
                """,
                (key, ten, mo_ta, yaml_text))

    print(f" [v] {len(mau)} mẫu dựng sẵn:")
    for key, ten, _, y in mau:
        print(f"     {key:16} {ten:36} {len(y):>6} ký tự")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
