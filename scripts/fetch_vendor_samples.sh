#!/usr/bin/env bash
# Tải log THẬT của bộ test elastic/integrations để kiểm các mẫu dựng sẵn.
#
#   bash scripts/fetch_vendor_samples.sh
#   uv run python scripts/eval_templates.py
#
# Không commit các file này (Elastic License 2.0) — thư mục đã nằm trong .gitignore.
# Chạy lại an toàn: mỗi file đích được làm rỗng trước khi tải.
set -euo pipefail
OUT="datasets/raw/_vendor"
B="https://raw.githubusercontent.com/elastic/integrations/main/packages"
mkdir -p "$OUT"

start() { : > "$OUT/$1"; }          # làm rỗng file đích
get() {                             # get <đường dẫn trong repo> <file đích>
  curl -fsSL -m 60 "$B/$1" >> "$OUT/$2"
  echo "" >> "$OUT/$2"
}

start fortigate.log
P=fortinet_fortigate/data_stream/log/_dev/test/pipeline
get $P/test-fortinet.log fortigate.log
get $P/test-fortinet-7-4.log fortigate.log

start cisco_asa.log
P=cisco_asa/data_stream/log/_dev/test/pipeline
get $P/test-asa.log cisco_asa.log
get $P/test-sample.log cisco_asa.log

# Sysmon: file test là {"events": [...]} — hệ thống tự bóc vỏ.
start sysmon.json
get windows/data_stream/sysmon_operational/_dev/test/pipeline/test-events.json sysmon.json

start aws_cloudtrail.jsonl
P=aws/data_stream/cloudtrail/_dev/test/pipeline
for n in console-login assume-role create-user create-access-key run-instances \
         stop-logging get-secret-value delete-trail attach-user-policy; do
  get "$P/test-$n-json.log" aws_cloudtrail.jsonl
done

start suricata_eve.jsonl
P=suricata/data_stream/eve/_dev/test/pipeline
for f in test-eve-alerts.log test-eve-small.log test-eve-dns-4-1-4.log test-eve-6-0.log; do
  get "$P/$f" suricata_eve.jsonl
done

start zeek.jsonl
for s in connection/_dev/test/pipeline/test-conn.log dns/_dev/test/pipeline/test-dns.log \
         http/_dev/test/pipeline/test-http.log; do
  get "zeek/data_stream/$s" zeek.jsonl
done

start paloalto.log
P=panw/data_stream/panos/_dev/test/pipeline
for f in inc-traffic inc-threat globalprotect authentication config audit; do
  get "$P/test-panw-panos-$f-sample.log" paloalto.log
done

# Windows Security: mỗi file test là {"events": [...]} — ghép nối tiếp; bộ đọc
# JSON đọc theo luồng nên nhiều object liền nhau vẫn đọc được.
start windows_security.json
P=system/data_stream/security/_dev/test/pipeline
for f in security-windows2012r2-logon security-windows2016-logoff \
         security-windows2016-4740-account-locked-out security-windows2012-4768 \
         security-windows2012-4769 security-windows2012-4771 security-windows2012-4776 \
         security-windows2016-4732 security-windows2016-4728 \
         security-windows2016-4726-account-deleted security-windows2016-4724-password-reset \
         security-windows2019-4688-process-created 4698-scheduled-task-created 1102 \
         security-5140-5145 security-windows2012-4778; do
  get "$P/test-$f.json" windows_security.json
done

# File .evtx THẬT ghi lại kỹ thuật tấn công (sbousseaden/EVTX-ATTACK-SAMPLES).
mkdir -p "$OUT/evtx"
E="https://raw.githubusercontent.com/sbousseaden/EVTX-ATTACK-SAMPLES/master"
for f in "Credential%20Access/CA_4624_4625_LogonType2_LogonProc_chrome.evtx" \
         "Lateral%20Movement/LM_WMI_4624_4688_TargetHost.evtx" \
         "Persistence/Network_Service_Guest_added_to_admins_4732.evtx" \
         "Defense%20Evasion/DE_1102_security_log_cleared.evtx" \
         "Credential%20Access/CA_sysmon_hashdump_cmd_meterpreter.evtx" \
         "Lateral%20Movement/LM_DCOM_MSHTA_LethalHTA_Sysmon_3_1.evtx"; do
  curl -fsSL -m 60 -o "$OUT/evtx/$(basename "$f")" "$E/$f"
done

# B9 — cặp (log thô, *-expected.json = đầu ra ECS của Elastic) để đo độ đúng:
#   uv run python scripts/ecs_accuracy.py
pair() {   # pair <mẫu> <đường dẫn file test trong repo>
  local d="$OUT/ecs_eval/$1"; mkdir -p "$d"
  local n; n=$(basename "$2")
  curl -fsSL -m 60 -o "$d/$n" "$B/$2"
  curl -fsSL -m 60 -o "$d/$n-expected.json" "$B/$2-expected.json"
}
P=fortinet_fortigate/data_stream/log/_dev/test/pipeline
pair fortigate $P/test-fortinet.log; pair fortigate $P/test-fortinet-7-4.log
P=cisco_asa/data_stream/log/_dev/test/pipeline
pair cisco_asa $P/test-asa.log; pair cisco_asa $P/test-sample.log
pair sysmon windows/data_stream/sysmon_operational/_dev/test/pipeline/test-events.json
P=aws/data_stream/cloudtrail/_dev/test/pipeline
for n in console-login assume-role create-user create-access-key run-instances stop-logging get-secret-value; do
  pair aws_cloudtrail "$P/test-$n-json.log"
done
P=system/data_stream/security/_dev/test/pipeline
for f in security-windows2012r2-logon security-windows2016-logoff security-windows2016-4740-account-locked-out \
         security-windows2012-4768 security-windows2012-4769 security-windows2012-4771 security-windows2012-4776 \
         security-windows2016-4732 security-windows2016-4726-account-deleted \
         security-windows2019-4688-process-created 1102 security-5140-5145; do
  pair windows_security "$P/test-$f.json"
done
P=suricata/data_stream/eve/_dev/test/pipeline
pair suricata_eve $P/test-eve-alerts.log; pair suricata_eve $P/test-eve-small.log; pair suricata_eve $P/test-eve-dns-4-1-4.log
pair zeek_json zeek/data_stream/connection/_dev/test/pipeline/test-conn.log
pair zeek_json zeek/data_stream/dns/_dev/test/pipeline/test-dns.log
pair zeek_json zeek/data_stream/http/_dev/test/pipeline/test-http.log
P=panw/data_stream/panos/_dev/test/pipeline
for f in inc-traffic inc-threat globalprotect; do pair paloalto "$P/test-panw-panos-$f-sample.log"; done

# B13
P=auditd/data_stream/log/_dev/test/pipeline
pair linux_auditd $P/test-auditd-raw.log; pair linux_auditd $P/test-auditd-useradd.log
P=iis/data_stream/access/_dev/test/pipeline
for f in test-iis-access.log test-iis10-access.log test-iis-8.log test-iis-access-72.log; do pair iis_w3c "$P/$f"; done
P=nginx/data_stream/access/_dev/test/pipeline
pair nginx_access $P/test-access.log; pair nginx_access $P/test-nginx.log
P=azure/data_stream/signinlogs/_dev/test/pipeline
for f in test-signinlogs-raw.log test-signinlogs-sample.log test-non-interactive-user.log test-service-principal.log; do
  pair entra_signin "$P/$f"
done
P=o365/data_stream/audit/_dev/test/pipeline
for f in test-azuread-sts-logon-events.json test-exchange-item-events.json test-bad-ips.json test-exchange-access-event.json; do
  pair o365_audit "$P/$f"
done
pair okta_system okta/data_stream/system/_dev/test/pipeline/test-okta-system-events.log
P=kubernetes/data_stream/audit_logs/_dev/test/pipeline
pair k8s_audit $P/test-audit.log; pair k8s_audit $P/test-kube-audit.log

ls -la "$OUT" "$OUT/evtx"
