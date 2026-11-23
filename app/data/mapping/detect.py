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

from app.data.mapping.engine import split_lines  # noqa: E402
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
_CEF_FIELD = r"(?:\\.|[^|\\])*"
_SYSLOG_PREFIX = (r"(?:(?P<syslog_ts>\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+"
                  r"(?P<host>\S+)\s+)?")

KNOWN_PATTERNS: list[tuple[str, str]] = [
    # CEF/LEEF ĐỨNG ĐẦU: dòng syslog bọc CEF cũng khớp mẫu syslog_bsd, và khi hoà
    # điểm mẫu đứng trước thắng.
    ("cef",
     r"^" + _SYSLOG_PREFIX + r"CEF:(?P<cef_version>\d+)\|"
     rf"(?P<dev_vendor>{_CEF_FIELD})\|(?P<dev_product>{_CEF_FIELD})\|"
     rf"(?P<dev_version>{_CEF_FIELD})\|(?P<sig_id>{_CEF_FIELD})\|"
     rf"(?P<cef_name>{_CEF_FIELD})\|(?P<severity>{_CEF_FIELD})\|(?P<ext>.*)$"),
    ("leef",
     r"^" + _SYSLOG_PREFIX + r"LEEF:(?P<leef_version>[\d.]+)\|"
     rf"(?P<dev_vendor>{_CEF_FIELD})\|(?P<dev_product>{_CEF_FIELD})\|"
     rf"(?P<dev_version>{_CEF_FIELD})\|(?P<sig_id>{_CEF_FIELD})\|(?P<attrs>.*)$"),
    # RFC 5424: <34>1 2026-11-21T10:00:00.003Z host app 1234 ID47 [sd] msg
    ("syslog_rfc5424",
     r"^<(?P<pri>\d{1,3})>1\s+(?P<ts>\S+)\s+(?P<host>\S+)\s+(?P<program>\S+)\s+"
     r"(?P<pid>\S+)\s+(?P<msgid>\S+)\s+(?P<sd>-|(?:\[(?:[^\]\\]|\\.)*\])+)"
     r"(?:\s+(?P<msg>.*))?$"),
    ("syslog_bsd",
     r"^(?:<(?P<pri>\d{1,3})>)?"
     r"(?P<syslog_ts>\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+"
     r"(?P<program>[\w\-/.]+)(?:\[(?P<pid>\d+)\])?:\s+(?P<msg>.*)$"),
    # rsyslog RSYSLOG_FileFormat / journald xuất ra: giờ ISO thay cho "Mar  7"
    ("syslog_iso",
     r"^(?:<(?P<pri>\d{1,3})>)?"
     r"(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+"
     r"(?P<host>\S+)\s+(?P<program>[\w\-/.]+)(?:\[(?P<pid>\d+)\])?:\s+(?P<msg>.*)$"),
    # Cả dòng là `khoá=giá trị` (FortiGate, nhiều appliance). Có thể có tiền tố
    # syslog. Cần >= 3 cặp để không bắt nhầm một câu văn có dấu "=".
    ("kv_line",
     r"^(?:<\d{1,3}>)?(?:\w{3}\s+\d+\s+\d{2}:\d{2}:\d{2}\s+\S+\s+)?"
     r'(?P<kv>[A-Za-z_][\w.\-]*=(?:"[^"]*"|\S*)'
     r'(?:\s+[A-Za-z_][\w.\-]*=(?:"[^"]*"|\S*)){2,})\s*$'),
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
      "subjectusername", "login")
_hint("user_domain", "domain", "targetdomainname", "userdomain")
_hint("host_name", "host", "hostname", "computer", "computername",
      "machine", "node")
# `devname` là tên THIẾT BỊ ghi log (FortiGate, Fortinet) — tường lửa ghi lại
# kết nối của máy khác, nên nó là observer_host, không phải host_name.
_hint("observer_host", "observerhost", "collector", "reporter", "logsource",
      "devicename", "sensor", "devname", "dvc")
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
# B12
_hint("dns_question_name", "qname", "queryname", "dnsquery", "dns.rrname", "rrname",
      "questionname", "dns.question.name")
_hint("tls_server_name", "sni", "servername", "tls.sni", "server_name",
      "tlsservername", "clientprovidedhostheader")
_hint("registry_path", "targetobject", "registrypath", "registrykey", "regkey")
_hint("user_target_name", "membername",
      "dstuser", "duser")
_hint("cloud_account_id", "recipientaccountid", "accountid", "subscriptionid",
      "cloudaccountid", "projectid")
_hint("cloud_region", "awsregion", "region", "cloudregion")
_hint("file_path", "filepath", "targetfilename", "filename")
_hint("file_hash_sha256", "sha256", "hashes", "filehash")
_hint("event_code", "eventid", "eventcode", "id", "signatureid", "msgid")
_hint("event_action", "action", "activity", "operation", "eventtype")
_hint("event_outcome", "outcome", "result", "status_desc", "success")
_hint("rule_name", "rulename", "signature", "alertname", "policy",
      "alert.signature", "sigmsg")
_hint("rule_severity", "severity", "priority", "level", "alert.severity")
_hint("message", "message", "msg", "description", "raw", "fullmessage")
# CEF / LEEF / Windows Event XML
_hint("observer_vendor", "devvendor")
_hint("observer_product", "devproduct")
_hint("event_code", "sigid")
_hint("rule_name", "cefname")
_hint("event_action", "act")
_hint("user_name", "suser", "usrname")
_hint("observer_host", "dvchost")
_hint("url_path", "request")
_hint("network_protocol", "app")
_hint("file_path", "fname")
_hint("timestamp", "systemtime", "start", "devtime")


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




def guess_time_format(samples: list[str]) -> str:
    """Đoán định dạng thời gian từ giá trị mẫu: tên có sẵn hoặc chuỗi strptime.

    Dùng chung danh sách với bộ máy nạp (timeparse.py), nên định dạng đề xuất
    ở đây chắc chắn đọc được lúc nạp thật.
    """
    from app.data.mapping.timeparse import guess_format
    return guess_format(samples)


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
    delimiter: str | None = None          # chỉ có với csv/tsv
    kv_fields: list[str] = field(default_factory=list)   # CEF `ext`, LEEF `attrs`
    kv_sep: str | None = None
    # Trường thô (`msg`/`rest`) có `k=v` bên trong -> bản nháp thêm `derive: kv`.
    derive_kv_from: str | None = None
    # Log nhiều dòng: regex mở đầu sự kiện (suy ra bởi infer.py).
    multiline_start: str | None = None
    # Giải thích cách suy luận (hiện cho người dùng khi không có mẫu sẵn).
    explanation: list[str] = field(default_factory=list)

    @property
    def mapped(self) -> list[FieldInfo]:
        return [f for f in self.fields if f.suggested_column]

    @property
    def unmapped(self) -> list[FieldInfo]:
        return [f for f in self.fields if not f.suggested_column]


# Trải phẳng JSON: dùng CHUNG với bộ máy nạp (engine.flatten). Hai bản riêng
# từng lệch nhau — bước dò trải phẳng còn bước nạp thì không — và mọi trường
# lồng nhau ánh xạ ra rỗng mà không báo lỗi.
from app.data.mapping.engine import flatten  # noqa: E402


def detect_format(sample: str) -> str:
    lines = [x for x in split_lines(sample) if x.strip()][:50]
    if not lines:
        return "text"
    head = sample.lstrip("\ufeff \t\r\n")
    if head.startswith("<") and re.search(r"<Event[\s>]", head[:4000]):
        return "xml"       # Windows Event XML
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
    # Log text có mẫu quen thuộc (syslog, Apache) thì KHÔNG phải CSV, dù vài
    # dòng tình cờ có cùng số dấu phẩy.
    for name, rx in KNOWN_PATTERNS:
        if name == "iso_kv":
            continue
        c = re.compile(rx)
        if sum(1 for x in lines if c.match(x)) / len(lines) > 0.5:
            return "text"
    # Log ứng dụng có mili giây sau DẤU PHẨY ("2026-11-21 09:00:00,123 INFO …"
    # — Python logging, log4j) bị bộ dò CSV coi là "2 cột". Mốc giờ đầu dòng
    # mà chính nó chứa dấu phẩy thì đây là log text, không phải CSV.
    from app.data.mapping.infer import tokenize
    firsts = [tokenize(x, 1) for x in lines]
    if sum(1 for t in firsts if t and t[0].kind == "ts" and "," in t[0].text) >= 0.8 * len(lines):
        return "text"
    return "csv" if _sniff_delimiter(sample) else "text"


_DELIMS = [",", ";", "\t", "|"]


def _sniff_delimiter(sample: str) -> str | None:
    """Đoán dấu phân cách CSV/TSV bằng module csv thật.

    Một dấu được chọn khi >= 60% dòng (sau bỏ dòng `#`) tách ra cùng một số cột
    >= 2. Tách bằng csv.reader chứ không đếm dấu phẩy: giá trị có ngoặc kép như
    "failed login, bad password" chứa dấu phẩy nhưng chỉ là MỘT cột.
    """
    import csv
    import io

    text = sample.lstrip("\ufeff")
    zeek = any(x.startswith("#fields") for x in split_lines(text)[:20])
    lines = [x for x in split_lines(text) if x.strip() and not x.startswith("#")][:50]
    if len(lines) < 2 and not (zeek and lines):
        return None
    best: tuple[float, str] | None = None
    for d in _DELIMS:
        try:
            rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=d))
        except csv.Error:
            continue
        widths = Counter(len(r) for r in rows if r)
        if not widths:
            continue
        w, n = widths.most_common(1)[0]
        share = n / sum(widths.values())
        if w >= 2 and share >= 0.6 and (best is None or (share, w) > (best[0], 0)):
            best = (share, d)
            if share == 1.0:
                break
    return best[1] if best else None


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
        from app.data.mapping.engine import unwrap_records
        values = unwrap_records(value)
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


INFERRED = "suy_luan"


def _try_infer(lines: list[str], min_rate: float) -> Detection | None:
    from app.data.mapping import infer

    inf = infer.infer(lines)
    if inf is None or inf.match_rate < max(min_rate - 0.01, 0.5):
        return None
    recs = infer.records(inf, lines)
    det = _summarize(recs, inf.events, "text", INFERRED, inf.regex, inf.match_rate)
    det.multiline_start = inf.multiline_start
    det.derive_kv_from = inf.derive_kv_from
    det.explanation = inf.explanation
    log.info("mapping.detect.inferred lines=%d events=%d match_rate=%.4f multiline=%s "
             "regex=%s", len(lines), inf.events, inf.match_rate,
             bool(inf.multiline_start), inf.regex)
    return det


def detect(sample_text: str, max_lines: int = 500) -> Detection:
    """Dò định dạng và bóc tên trường từ vài trăm dòng đầu."""
    lines = [x for x in split_lines(sample_text) if x.strip()][:max_lines]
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

    if fmt == "xml":
        from app.data.mapping import engine

        recs = engine.xml_records(sample_text)
        result = _summarize(recs, len(recs), "xml", match_rate=1.0 if recs else 0.0)
        log.info("mapping.detect.result format=xml events=%d fields=%s",
                 len(recs), [f.name for f in result.fields])
        return result

    if fmt == "csv":
        from types import SimpleNamespace

        from app.data.mapping import engine

        delim = _sniff_delimiter(sample_text) or ","
        fmt = "tsv" if delim == "\t" else "csv"
        fake = SimpleNamespace(parse=SimpleNamespace(
            format=fmt, delimiter=delim, has_header=True))
        header, parsed = engine.read_delimited(fake, split_lines(sample_text)[:max_lines + 20])
        recs = [r for _, r, _ in parsed if r is not None]
        result = _summarize(recs, len(parsed), fmt,
                            match_rate=len(recs) / len(parsed) if parsed else 0)
        result.delimiter = delim
        log.info("mapping.detect.result format=%s delimiter=%r records=%d "
                 "bad_rows=%d fields=%s", fmt, delim, len(recs),
                 len(parsed) - len(recs), [f.name for f in result.fields])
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

    # Không khớp mẫu nào — hoặc chỉ khớp mẫu bắt-tất-cả `iso_kv` ("giờ + phần
    # còn lại") — thì TỰ SUY RA cách bóc từ chính dữ liệu (infer.py, B10).
    if best is None or best[1] == "iso_kv":
        inferred = _try_infer(lines, best[0] if best else 0.5)
        if inferred is not None:
            return inferred
    if best is None:
        log.warning("mapping.detect.no_match format=text lines=%d patterns=%s",
                    len(lines), [name for name, _ in KNOWN_PATTERNS])
        return Detection("text", None, None, 0.0, len(lines), [])

    rate, name, rx, recs = best

    # CEF/LEEF/kv_line: bung phần `khoá=giá trị` thành trường riêng.
    if name in ("cef", "leef", "kv_line"):
        from app.data.mapping import engine

        group, sep = {"cef": ("ext", None), "leef": ("attrs", "\\t"),
                      "kv_line": ("kv", "quoted")}[name]
        for r in recs:
            for k, v in engine.expand_kv(r.pop(group, ""), sep).items():
                r.setdefault(k, v)
        result = _summarize(recs, len(lines), "text", name, rx, rate)
        result.kv_fields = [group]
        result.kv_sep = sep
        return result
    log.info("mapping.detect.result format=text pattern=%s lines=%d records=%d "
             "match_rate=%.4f fields=%s", name, len(lines), len(recs), rate,
             [k for k in recs[0]] if recs else [])

    # Nhiều log thiết bị mạng nhét key=value vào phần đuôi — bóc thêm.
    #
    # ĐÃ VẤP: trước đây chỉ bước DÒ bóc phần này; bộ máy nạp thì không, nên
    # người dùng ánh xạ `rhost` mà lúc nạp ra rỗng. Nay bóc bằng đúng hàm của
    # bộ máy (split_kv) và ghi thành bước `derive` trong bản nháp YAML.
    from app.data.mapping import engine

    tail_group = "msg" if "msg" in (recs[0] if recs else {}) else "rest"
    found = 0
    for r in recs:
        kv = engine.split_kv(r.get(tail_group) or "")
        if kv:
            found += 1
        for k, v in kv.items():
            r.setdefault(k, v)

    result = _summarize(recs, len(lines), "text", name, rx, rate)
    if found:
        result.derive_kv_from = tail_group
    return result


def detection_payload(det: Detection) -> dict[str, Any]:
    """Kết quả dò -> JSON cho giao diện. MỘT định nghĩa cho /api/ingest/analyze
    và /api/mapping/infer-pattern — hai bản riêng sẽ lệch nhau (bẫy 3)."""
    return {
        "format": det.format,
        "pattern_name": det.pattern_name,
        # Bước dựng YAML (build-yaml) cần ĐỦ những gì bước dò đã dùng để bóc
        # trường — thiếu một thứ là trường người dùng thấy ở đây ra rỗng lúc nạp.
        "pattern_regex": det.pattern_regex,
        "delimiter": det.delimiter,
        "kv_fields": det.kv_fields,
        "kv_sep": det.kv_sep,
        "derive_kv_from": det.derive_kv_from,
        "multiline_start": det.multiline_start,
        # Không có mẫu sẵn -> hệ thống tự suy ra cách bóc; giải thích để người
        # dùng kiểm tra lại thay vì tin mù.
        "explanation": det.explanation,
        "match_rate": round(det.match_rate, 4),
        "line_count": det.line_count,
        "fields": [
            {"name": f.name, "type": f.inferred_type,
             "fill_rate": round(f.fill_rate, 3),
             "distinct": f.distinct_count,
             "samples": f.samples[:3],
             "suggested_column": f.suggested_column,
             # Định dạng giờ đoán từ giá trị mẫu — giao diện điền sẵn khi
             # người dùng chọn cột thời gian cho trường này.
             "time_format": (guess_time_format(f.samples)
                             if f.suggested_column in ("timestamp", "event_end")
                             or f.inferred_type == "datetime" else None)}
            for f in det.fields],
        "mapped_count": len(det.mapped),
        "unmapped_count": len(det.unmapped),
    }


def detection_from_regex(lines: list[str], regex: str, multiline_start: str | None,
                         pattern_name: str = INFERRED) -> Detection:
    """Áp một regex (do người / AI đưa) lên mẫu -> Detection như bước dò."""
    from app.data.mapping import infer

    inf = infer.Inferred(regex=regex, match_rate=0.0, multiline_start=multiline_start)
    recs = infer.records(inf, lines)
    events = infer.events_of(lines, multiline_start)
    from app.data.mapping.engine import split_kv
    msgs = [r.get("msg", "") for r in recs]
    kv = sum(1 for x in msgs if split_kv(x)) / max(len(msgs), 1) >= 0.3
    if kv:
        inf.derive_kv_from = "msg"
        recs = infer.records(inf, lines)
    det = _summarize(recs, len(events), "text", pattern_name, regex,
                     len(recs) / max(len(events), 1))
    det.multiline_start = multiline_start
    det.derive_kv_from = inf.derive_kv_from
    return det


# ══════════════════════════════════════════════════════════════════════
# SINH BẢN NHÁP YAML
# ══════════════════════════════════════════════════════════════════════
def _type_for_column(column: str, inferred: str) -> str:
    """Kiểu ép của trường theo CỘT ĐÍCH, không theo giá trị mẫu.

    ĐÃ VẤP (nạp thật CEF, 08/11/2026): `sig_id=100` được dò là số nên nháp ghi
    `event_code: {type: uint16}`, nhưng cột `event_code` là chuỗi — ClickHouse từ
    chối chèn (`'int' object has no attribute 'encode'`). Test chạy thử không
    thấy vì nó không chèn thật. Kiểu phải lấy từ schema chuẩn.
    """
    from app.data.schema import BY_NAME

    col = BY_NAME.get(column)
    if col is None:
        return inferred
    t = col.ch_type
    if "IPv4" in t or "IPv6" in t:
        return "ip"
    if "DateTime" in t:
        return "datetime"
    if "UInt16" in t:
        return "uint16"
    if "UInt32" in t:
        return "uint32"
    if "UInt64" in t:
        return "uint64"
    if "Float" in t:
        return "float"
    if "String" in t:
        return "str"
    return inferred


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
    if det.format in ("csv", "tsv"):
        lines.append("  has_header: true")
        if det.delimiter and not (det.format == "tsv" and det.delimiter == "\t") \
                and not (det.format == "csv" and det.delimiter == ","):
            lines.append(f"  delimiter: \"{'\\\\t' if det.delimiter == chr(9) else det.delimiter}\"")
    if det.format == "text" and det.pattern_regex:
        lines += [
            "  patterns:",
            f"    - name: {det.pattern_name}",
            "      regex: |",
        ]
        lines += [f"        {det.pattern_regex}"]
        lines.append("  on_no_match: keep_unparsed")
        if det.multiline_start:
            lines.append(f"  multiline: {{start: {json.dumps(det.multiline_start)}}}"
                         "   # log nhiều dòng — dòng không khớp được nối vào sự kiện trước")
        if det.kv_fields:
            lines.append(f"  kv_fields: [{', '.join(det.kv_fields)}]"
                         "   # bung phần khoá=giá trị thành trường riêng")
            if det.kv_sep:
                lines.append(f"  kv_sep: {json.dumps(det.kv_sep)}")

    if det.derive_kv_from:
        lines += ["", "# Phần đuôi dòng log có khoá=giá trị — bóc thành trường riêng.",
                  "derive:",
                  f"  - {{from: {det.derive_kv_from}, kv: {{}}}}"]

    lines += ["", "map:"]
    seen: set[str] = set()
    # Nhiều trường cùng đoán ra MỘT cột (vd. syslog_ts và rt đều là timestamp):
    # chọn trường được điền nhiều nhất. Chọn "trường đầu tiên" từng chọn nhầm
    # một trường thưa, làm cả cột rỗng.
    chosen: dict[str, FieldInfo] = {}
    for f in det.mapped:
        cur = chosen.get(f.suggested_column)
        if cur is None or f.fill_rate > cur.fill_rate:
            chosen[f.suggested_column] = f
    for f in det.mapped:
        if chosen[f.suggested_column] is not f:
            lines.append(f"  # {f.suggested_column} đã ánh xạ từ "
                         f"'{chosen[f.suggested_column].name}'; "
                         f"'{f.name}' có thể là nguồn thay thế")
            continue
        seen.add(f.suggested_column)
        ftype = _type_for_column(f.suggested_column, f.inferred_type)
        extra = ""
        if f.suggested_column == "timestamp":
            # Đoán định dạng thời gian từ chính giá trị mẫu, đừng mặc định
            # iso8601: syslog BSD ("Mar  7 03:04:55") rất phổ biến và nó
            # KHÔNG có năm, nên phải khai year_hint kèm theo.
            tf = guess_time_format(f.samples)
            ftype = "datetime"
            # strptime có dấu cách, `%`, `:` — phải đặt trong ngoặc kép YAML.
            extra = f", parse: {json.dumps(tf)}" if "%" in tf else f", parse: {tf}"
            if tf == "syslog_bsd":
                extra += ", year_hint: from_filename"
        sample = f", samples={f.samples[:2]}" if f.samples else ""
        lines.append(
            f"  {f.suggested_column}: {{from: {f.name}, "
            f"type: {ftype}{extra}}}"
            f"   # fill={f.fill_rate:.0%}{sample}")

    # Windows Security: EventID 4624/4625 là đăng nhập thành công / thất bại.
    # Gợi ý sẵn luật thay vì bắt người dùng tự viết bảng tra.
    ec = chosen.get("event_code")
    if ec and any(v in {"4624", "4625", "4634"} for v in ec.samples):
        for col, block in (
            ("event_outcome", ['  event_outcome:', f'    from: {ec.name}', '    lookup:',
                               '      "4624": success', '      "4625": failure',
                               '    default: ""']),
            ("event_action", ['  event_action:', f'    from: {ec.name}', '    lookup:',
                              '      "4624": logon', '      "4625": logon',
                              '      "4634": logoff', '    default: logon']),
        ):
            if col not in seen:
                lines += block
                seen.add(col)
        if "event_category" not in seen:
            lines.append("  event_category: {const: authentication}")
            seen.add("event_category")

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
        # `message` (dòng gốc) đứng cuối: thiếu nó thì hai request khác nhau
        # trong cùng một giây, cùng IP sẽ trùng mã sự kiện.
        "  fields: [timestamp, " + ", ".join(
            sorted(seen & {"source_ip", "source_port", "host_name",
                           "user_name", "event_code"}) + ["message"]) + "]",
        "",
        "quality:",
        "  - {check: parse_rate, threshold: 0.95, severity: error}",
        "  - {check: not_null, column: timestamp, threshold: 1.00, severity: error}",
    ]
    return "\n".join(lines) + "\n"
