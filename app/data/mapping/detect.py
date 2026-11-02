"""Tự dò định dạng và đề xuất bản nháp quy tắc ánh xạ (mục 3B.3).

Đây là nửa TẤT ĐỊNH của "Mapping Engine (Rules + AI)" trong sơ đồ ở
docs/ingestion_module.md. Nó không gọi AI:

    tải file lên -> dò định dạng -> bóc tên trường + giá trị mẫu
                 -> đoán cột đích theo tên -> bản nháp YAML

Nửa còn lại (AI đề xuất cho những trường mà quy tắc tên không đoán được) sẽ
dùng chính bản nháp này làm đầu vào, nên phần tất định càng tốt thì AI càng
ít việc và càng ít cơ hội sai.

Quan trọng: bản nháp LUÔN phải có người xem lại rồi mới duyệt. Nó là gợi ý,
không phải kết luận.
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("aes.ingest.detect")

# ══════════════════════════════════════════════════════════════════════
# THƯ VIỆN MẪU CÓ SẴN — thử trước khi bắt người dùng tự viết regex
# ══════════════════════════════════════════════════════════════════════
KNOWN_PATTERNS: list[tuple[str, str]] = [
    ("syslog_bsd",
     r"^(?P<syslog_ts>\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+"
     r"(?P<program>[\w\-/]+)(?:\[(?P<pid>\d+)\])?:\s+(?P<msg>.*)$"),
    ("apache_combined",
     r'^(?P<client_ip>\S+)\s+\S+\s+(?P<remote_user>\S+)\s+\[(?P<ts>[^\]]+)\]\s+'
     r'"(?P<method>[A-Z]+)\s+(?P<path>\S*)\s+\S+"\s+(?P<status>\d{3})\s+'
     r'(?P<size>\S+)\s+"(?P<referer>[^"]*)"\s+"(?P<ua>[^"]*)"'),
    ("apache_common",
     r'^(?P<client_ip>\S+)\s+\S+\s+(?P<remote_user>\S+)\s+\[(?P<ts>[^\]]+)\]\s+'
     r'"(?P<method>[A-Z]+)\s+(?P<path>\S*)\s+\S+"\s+(?P<status>\d{3})\s+(?P<size>\S+)'),
    ("iso_kv",
     r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\S*)\s+(?P<rest>.*)$"),
]

# Cặp key=value trong phần đuôi của nhiều loại log thiết bị mạng.
KV_RE = re.compile(r'(?P<k>[A-Za-z_][\w.\-]*)=(?:"(?P<qv>[^"]*)"|(?P<v>\S+))')

# ══════════════════════════════════════════════════════════════════════
# ĐOÁN CỘT ĐÍCH THEO TÊN TRƯỜNG
# ══════════════════════════════════════════════════════════════════════
# Khoá là tên trường nguồn (đã hạ chữ thường, bỏ dấu _ . -), giá trị là cột
# canonical. Danh sách gom từ tên thật của Sysmon, Windows Security, Zeek,
# Suricata, iptables, pfSense, fortigate.
NAME_HINTS: dict[str, str] = {}


def _hint(column: str, *aliases: str) -> None:
    for a in aliases:
        NAME_HINTS[re.sub(r"[_.\-]", "", a.lower())] = column


_hint("timestamp", "timestamp", "ts", "time", "eventtime", "timecreated",
      "utctime", "datetime", "date", "@timestamp", "start_time", "stime",
      "syslog_ts", "eventtimestamp", "logtime", "rt")
_hint("source_ip", "srcip", "src_ip", "source.ip", "sourceip", "ipaddress",
      "src", "saddr", "id.orig_h", "clientip", "remoteip", "srcaddr")
_hint("destination_ip", "dstip", "dst_ip", "destination.ip", "destip", "dst",
      "daddr", "id.resp_h", "destaddr", "targetip", "dest_ip", "destinationip")
_hint("source_port", "srcport", "src_port", "sport", "id.orig_p", "ipport",
      "sourceport", "spt")
_hint("destination_port", "dstport", "dst_port", "dport", "id.resp_p",
      "destinationport", "dpt", "dest_port", "destport", "targetport")
_hint("user_name", "user", "username", "targetusername", "accountname",
      "subjectusername", "uid", "login")
_hint("user_domain", "domain", "targetdomainname", "userdomain")
_hint("host_name", "host", "hostname", "computer", "computername", "devname",
      "machine", "node")
_hint("observer_host", "observerhost", "collector", "reporter", "logsource",
      "devicename", "sensor")
_hint("process_name", "process", "processname", "image", "proc", "comm")
_hint("process_command_line", "commandline", "cmdline", "cmd", "command")
_hint("process_pid", "pid", "processid")
_hint("process_parent_name", "parentimage", "parentprocessname", "ppid_name")
_hint("network_transport", "proto", "protocol", "transport", "ipproto")
_hint("network_protocol", "service", "appproto", "app_proto", "applicationprotocol")
_hint("network_connection_state", "connstate", "conn_state", "state", "tcpflags")
_hint("network_direction", "direction", "flowdirection")
_hint("source_bytes", "origbytes", "orig_bytes", "sbytes", "bytesout",
      "bytessent", "sentbytes")
_hint("destination_bytes", "respbytes", "resp_bytes", "dbytes", "bytesin",
      "bytesreceived", "rcvdbytes", "size")
_hint("source_packets", "origpkts", "orig_pkts", "spkts", "packetsout")
_hint("destination_packets", "resppkts", "resp_pkts", "dpkts", "packetsin")
_hint("http_method", "method", "httpmethod", "requestmethod")
_hint("http_response_status_code", "status", "statuscode", "responsecode",
      "httpstatus", "respcode")
_hint("url_path", "path", "uri", "uripath", "requesturi", "url",
      "http.url", "requestpath")
_hint("url_domain", "domain_name", "vhost", "sitename", "urldomain",
      "http.hostname", "hostheader")
_hint("user_agent", "useragent", "ua", "httpuseragent")
_hint("file_path", "filepath", "targetfilename", "filename")
_hint("file_hash_sha256", "sha256", "hashes", "filehash")
_hint("event_code", "eventid", "eventcode", "id", "signatureid", "msgid")
_hint("event_action", "action", "activity", "operation", "eventtype")
_hint("event_outcome", "outcome", "result", "status_desc", "success")
_hint("rule_name", "rulename", "signature", "alertname", "policy",
      "alert.signature", "sigmsg")
_hint("rule_severity", "severity", "priority", "level", "alert.severity")
_hint("message", "message", "msg", "description", "raw", "fullmessage")


def guess_column(field_name: str) -> str | None:
    key = re.sub(r"[_.\-]", "", field_name.lower())
    if key in NAME_HINTS:
        return NAME_HINTS[key]
    # Thử bỏ tiền tố kiểu "winlog.event_data.TargetUserName"
    tail = re.sub(r"[_.\-]", "", field_name.split(".")[-1].lower())
    return NAME_HINTS.get(tail)


# ══════════════════════════════════════════════════════════════════════
# SUY RA KIỂU TỪ GIÁ TRỊ
# ══════════════════════════════════════════════════════════════════════
_IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}")


_SYSLOG_BSD_RE = re.compile(r"^\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2}$")
_APACHE_CLF_RE = re.compile(r"^\d{2}/\w{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4}$")


def guess_time_format(samples: list[str]) -> str:
    """Đoán định dạng thời gian từ giá trị mẫu."""
    for v in samples:
        v = v.strip()
        if _SYSLOG_BSD_RE.match(v):
            return "syslog_bsd"
        if _APACHE_CLF_RE.match(v):
            return "apache_clf"
        if _ISO.match(v):
            return "iso8601"
        if re.fullmatch(r"\d{13}", v):
            return "epoch_ms"
        if re.fullmatch(r"\d{10}", v):
            return "epoch"
    return "iso8601"


def guess_type(values: list[str]) -> str:
    vals = [v for v in values if v not in ("", "-", "None", "null")]
    if not vals:
        return "str"
    if all(_IPV4.match(v) for v in vals):
        return "ipv4"
    if all(_ISO.match(v) for v in vals):
        return "datetime"
    if all(re.fullmatch(r"-?\d+", v) for v in vals):
        n = max(abs(int(v)) for v in vals)
        return "uint16" if n <= 65535 else "uint64"
    if all(re.fullmatch(r"-?\d+\.\d+", v) for v in vals):
        return "float"
    return "str"


# ══════════════════════════════════════════════════════════════════════
# KẾT QUẢ DÒ
# ══════════════════════════════════════════════════════════════════════
@dataclass
class FieldInfo:
    name: str
    inferred_type: str
    fill_rate: float
    samples: list[str]
    suggested_column: str | None
    distinct_count: int


@dataclass
class Detection:
    format: str
    pattern_name: str | None
    pattern_regex: str | None
    match_rate: float
    line_count: int
    fields: list[FieldInfo] = field(default_factory=list)

    @property
    def mapped(self) -> list[FieldInfo]:
        return [f for f in self.fields if f.suggested_column]

    @property
    def unmapped(self) -> list[FieldInfo]:
        return [f for f in self.fields if not f.suggested_column]


def flatten(obj: dict[str, Any], prefix: str = "", depth: int = 3) -> dict[str, Any]:
    """Trải phẳng object JSON lồng nhau thành khoá có dấu chấm.

    {"alert": {"signature": "X"}} -> {"alert.signature": "X"}

    Cần vì phần lớn log JSON hiện đại (Suricata, Winlogbeat, Zeek JSON) đặt
    trường quan trọng trong object con. Không trải phẳng thì chúng bị ép thành
    chuỗi JSON và quy tắc ánh xạ không trỏ tới được.
    """
    out: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and depth > 0:
            out.update(flatten(v, f"{key}.", depth - 1))
        elif isinstance(v, list):
            out[key] = json.dumps(v, ensure_ascii=False)
        else:
            out[key] = v
    return out


def detect_format(sample: str) -> str:
    lines = [x for x in sample.splitlines() if x.strip()][:50]
    if not lines:
        return "text"
    json_text = sample.lstrip("\ufeff \t\r\n")
    try:
        value = json.loads(json_text)
        if isinstance(value, (dict, list)):
            return "jsonl"
    except (json.JSONDecodeError, ValueError):
        pass
    ok = 0
    for x in lines:
        try:
            json.loads(x)
            ok += 1
        except (json.JSONDecodeError, ValueError):
            pass
    if ok / len(lines) > 0.8:
        return "jsonl"
    first = lines[0]
    if first.count("\t") >= 2:
        return "tsv"
    # CSV: nhiều dấu phẩy và số dấu phẩy ổn định giữa các dòng
    commas = Counter(x.count(",") for x in lines)
    top, n = commas.most_common(1)[0]
    if top >= 2 and n / len(lines) > 0.8 and '"' not in first[:40]:
        return "csv"
    return "text"


def _json_records(text: str) -> list[dict[str, Any]]:
    """Đọc JSONL, JSON object nhiều dòng hoặc JSON array."""
    decoder = json.JSONDecoder()
    text = text.lstrip("\ufeff \t\r\n")
    records: list[dict[str, Any]] = []
    pos = 0
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            break
        value, pos = decoder.raw_decode(text, pos)
        values = value if isinstance(value, list) else [value]
        records.extend(v for v in values if isinstance(v, dict))
    return records


def _summarize(records: list[dict[str, Any]], line_count: int,
               fmt: str, pattern_name=None, pattern_regex=None,
               match_rate=1.0) -> Detection:
    keys: list[str] = []
    for r in records:
        for k in r:
            if k not in keys and not k.startswith("_"):
                keys.append(k)

    fields = []
    for k in keys:
        vals = [str(r.get(k, "")) for r in records]
        nonempty = [v for v in vals if v not in ("", "-")]
        fields.append(FieldInfo(
            name=k,
            inferred_type=guess_type(nonempty[:30]),
            fill_rate=len(nonempty) / len(vals) if vals else 0.0,
            samples=list(dict.fromkeys(nonempty))[:3],
            suggested_column=guess_column(k),
            distinct_count=len(set(nonempty)),
        ))
    return Detection(fmt, pattern_name, pattern_regex, match_rate,
                     line_count, fields)


def detect(sample_text: str, max_lines: int = 500) -> Detection:
    """Dò định dạng và bóc tên trường từ vài trăm dòng đầu."""
    lines = [x for x in sample_text.splitlines() if x.strip()][:max_lines]
    fmt = detect_format(sample_text)
    log.debug("mapping.detect.start format=%s nonempty_lines=%d max_lines=%d",
              fmt, len(lines), max_lines)

    if fmt == "jsonl":
        try:
            recs = [flatten(x) for x in _json_records(sample_text)]
        except (json.JSONDecodeError, ValueError):
            recs = []
        result = _summarize(recs, len(lines), fmt,
                            match_rate=len(recs) / len(lines) if lines else 0)
        log.info("mapping.detect.result format=%s pattern=jsonl lines=%d "
                 "records=%d match_rate=%.4f fields=%s", fmt, len(lines),
                 len(recs), result.match_rate, [f.name for f in result.fields])
        return result

    if fmt in ("csv", "tsv"):
        sep = "\t" if fmt == "tsv" else ","
        header = [h.strip().lstrip("﻿") for h in lines[0].split(sep)]
        recs = [dict(zip(header, x.split(sep))) for x in lines[1:]]
        result = _summarize(recs, len(lines), fmt)
        log.info("mapping.detect.result format=%s pattern=delimited lines=%d "
                 "records=%d fields=%s", fmt, len(lines), len(recs),
                 [f.name for f in result.fields])
        return result

    # text: thử thư viện mẫu, chọn mẫu khớp nhiều dòng nhất
    best: tuple[float, str, str, list[dict]] | None = None
    for name, rx in KNOWN_PATTERNS:
        compiled = re.compile(rx)
        recs = []
        for x in lines:
            m = compiled.match(x)
            if m:
                recs.append({k: (v or "") for k, v in m.groupdict().items()})
        rate = len(recs) / len(lines) if lines else 0
        if rate > 0.5 and (best is None or rate > best[0]):
            best = (rate, name, rx, recs)

    if best is None:
        log.warning("mapping.detect.no_match format=text lines=%d patterns=%s",
                    len(lines), [name for name, _ in KNOWN_PATTERNS])
        return Detection("text", None, None, 0.0, len(lines), [])

    rate, name, rx, recs = best
    log.info("mapping.detect.result format=text pattern=%s lines=%d records=%d "
             "match_rate=%.4f fields=%s", name, len(lines), len(recs), rate,
             [k for k in recs[0]] if recs else [])

    # Nhiều log thiết bị mạng nhét key=value vào phần đuôi — bóc thêm.
    extra_keys: Counter = Counter()
    for r, line in zip(recs, lines):
        tail = r.get("msg") or r.get("rest") or ""
        for m in KV_RE.finditer(tail):
            k = m.group("k")
            r[k] = m.group("qv") if m.group("qv") is not None else m.group("v")
            extra_keys[k] += 1

    return _summarize(recs, len(lines), "text", name, rx, rate)


# ══════════════════════════════════════════════════════════════════════
# SINH BẢN NHÁP YAML
# ══════════════════════════════════════════════════════════════════════
def draft_yaml(det: Detection, source_id: str) -> str:
    """Bản nháp quy tắc ánh xạ. LUÔN phải có người xem lại rồi mới duyệt."""
    lines = [
        f"# BẢN NHÁP tự sinh cho nguồn '{source_id}'.",
        f"# Định dạng dò được: {det.format}"
        + (f" (mẫu '{det.pattern_name}', khớp {det.match_rate:.0%})"
           if det.pattern_name else ""),
        f"# {len(det.mapped)}/{len(det.fields)} trường đoán được cột đích.",
        "#",
        "# PHẢI xem lại trước khi duyệt. Những trường không đoán được nằm ở",
        "# cuối file dưới dạng chú thích — hoặc ánh xạ tay, hoặc để chúng tự",
        "# rơi vào extra_fields.",
        "",
        f"id: {source_id}",
        "version: 1",
        f'display_name: "TODO — mô tả nguồn log này"',
        "",
        "observer:",
        '  vendor: "TODO"',
        '  product: "TODO"',
        '  type: "TODO"   # endpoint | network | firewall | ids | webserver',
        "",
        "parse:",
        f"  format: {det.format}",
    ]
    if det.format == "text" and det.pattern_regex:
        lines += [
            "  patterns:",
            f"    - name: {det.pattern_name}",
            "      regex: |",
        ]
        lines += [f"        {det.pattern_regex}"]
        lines.append("  on_no_match: keep_unparsed")

    lines += ["", "map:"]
    seen: set[str] = set()
    for f in det.mapped:
        if f.suggested_column in seen:
            lines.append(f"  # {f.suggested_column} đã ánh xạ ở trên; "
                         f"'{f.name}' có thể là nguồn thay thế")
            continue
        seen.add(f.suggested_column)
        ftype = f.inferred_type
        extra = ""
        if f.suggested_column == "timestamp":
            # Đoán định dạng thời gian từ chính giá trị mẫu, đừng mặc định
            # iso8601: syslog BSD ("Mar  7 03:04:55") rất phổ biến và nó
            # KHÔNG có năm, nên phải khai year_hint kèm theo.
            tf = guess_time_format(f.samples)
            ftype = "datetime"
            extra = f", parse: {tf}"
            if tf == "syslog_bsd":
                extra += ", year_hint: from_filename"
        sample = f", samples={f.samples[:2]}" if f.samples else ""
        lines.append(
            f"  {f.suggested_column}: {{from: {f.name}, "
            f"type: {ftype}{extra}}}"
            f"   # fill={f.fill_rate:.0%}{sample}")

    if "event_category" not in seen:
        lines.append('  event_category: {const: "TODO"}'
                     '   # authentication | network | process | web | file')
    if "event_kind" not in seen:
        lines.append("  event_kind: {const: event}")
    if "message" not in seen:
        lines.append("  message: {from: _raw, type: str}")

    if det.unmapped:
        lines += ["", "# Không đoán được cột đích — xem lại thủ công:"]
        for f in det.unmapped:
            lines.append(f"#   {f.name:28} type={f.inferred_type:8} "
                         f"fill={f.fill_rate:.0%}  vd: {f.samples[:2]}")

    lines += [
        "",
        "extra_fields:",
        "  mode: rest",
        f'  prefix: "{source_id}."',
        "",
        "event_id:",
        "  strategy: hash",
        "  fields: [timestamp, " + ", ".join(
            sorted(seen & {"source_ip", "source_port", "host_name",
                           "user_name", "event_code"})) + "]",
        "",
        "quality:",
        "  - {check: parse_rate, threshold: 0.95, severity: error}",
        "  - {check: not_null, column: timestamp, threshold: 1.00, severity: error}",
    ]
    return "\n".join(lines) + "\n"
