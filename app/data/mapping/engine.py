"""Bộ máy áp quy tắc ánh xạ: dòng log thô -> bộ cột chung.

Quy tắc cứng: **bộ máy này KHÔNG bao giờ gọi AI.**

AI tham gia vào giai đoạn THIẾT KẾ (đề xuất bản nháp file YAML, người duyệt),
không tham gia giai đoạn THỰC THI. Bốn lý do:

  1. Cùng một dòng log, chạy 100 lần phải ra 100 kết quả giống hệt.
  2. Không ai trả nổi tiền gọi AI cho 2 triệu dòng mỗi ngày, và cũng không đợi nổi.
  3. Nếu bộ chuẩn hoá gọi AI thì mỗi dòng log sẽ đi ra ngoài — phá huỷ luận
     điểm chính của cả đề tài.
  4. Sai thì sửa được: lỗi nằm trong file YAML đọc được, so sánh phiên bản được.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import re
from dataclasses import dataclass, field
from typing import Any

from app.data.mapping.spec import Condition, FieldSpec, MappingRule, Rule



def split_lines(text: str) -> list[str]:
    """Tách dòng CHỈ ở \n / \r\n.

    ĐÃ VẤP: str.splitlines() còn tách ở \x1c-\x1e, \x0b, \x0c, \x85,
    \u2028. auditd "enriched" dùng đúng \x1d để ngăn phần thô với phần đã làm
    giàu (`... res=success'\x1dUID="root" AUID="admin"`) -> mỗi bản ghi bị cắt
    đôi, nửa sau thành dòng rác. Mọi chỗ tách log thành dòng phải dùng hàm này.
    """
    return text.replace("\r\n", "\n").split("\n")


class MappingError(ValueError):
    pass


@dataclass
class ParsedRow:
    """Một dòng sau khi bóc tách, trước khi ánh xạ."""

    fields: dict[str, str]
    pattern_name: str
    raw_line: str
    line_number: int


@dataclass
class MappingStats:
    total: int = 0
    parsed: int = 0
    unparsed: int = 0
    pattern_hits: dict[str, int] = field(default_factory=dict)
    cast_failures: dict[str, int] = field(default_factory=dict)
    ipv6: dict[str, int] = field(default_factory=dict)   # IP chỉ có ở cột *_address
    cast_samples: dict[str, str] = field(default_factory=dict)  # giá trị hỏng đầu tiên
    no_timestamp: int = 0     # bản ghi bị loại vì không đọc được thời gian

    @property
    def parse_rate(self) -> float:
        return self.parsed / self.total if self.total else 0.0


# ══════════════════════════════════════════════════════════════════════
# BƯỚC 1 — BÓC DÒNG THÔ
# ══════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# KEY=VALUE (CEF / LEEF)
# ══════════════════════════════════════════════════════════════════════
# Khoá CEF nằm sau khoảng trắng và đứng trước dấu `=`; giá trị chạy tới khoá kế
# tiếp nên CÓ THỂ chứa dấu cách (`msg=Failed login for bob`). Hai thoát nghĩa
# của chuẩn: `\=` và `\\`.
_CEF_KEY = re.compile(r"(?:(?<=\s)|^)([A-Za-z][\w.\-\[\]]*)=")


def _unescape_kv(v: str) -> str:
    return (v.replace("\\n", "\n").replace("\\=", "=").replace("\\|", "|")
             .replace("\\\\", "\\"))


def expand_kv(text: str, sep: str | None = None) -> dict[str, str]:
    """Bung `a=1 b=hello world c=3` thành {a: '1', b: 'hello world', c: '3'}.

    `sep` None: kiểu CEF (xem trên). `sep` khác: tách theo `sep` (LEEF 1.0 dùng
    TAB) rồi tách từng phần ở dấu `=` đầu tiên.
    """
    out: dict[str, str] = {}
    if sep == "quoted":
        return split_kv(text)
    if sep:
        sep = "\t" if sep in {"\\t", "tab"} else sep
        for part in text.split(sep):
            k, eq, v = part.partition("=")
            if eq and k.strip():
                out[k.strip()] = _unescape_kv(v.strip())
        return out
    ms = list(_CEF_KEY.finditer(text))
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        out[m.group(1)] = _unescape_kv(text[m.end():end].strip())
    return out


_QKV_CACHE: dict[str, re.Pattern] = {}


def _strip_quotes(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def split_kv(text: str, pair_sep: str | None = None,
             kv_sep: str = "=") -> dict[str, str]:
    """Tách `k=v` kiểu thiết bị mạng: giá trị có dấu cách nằm trong ngoặc kép.

    `date=2026-11-21 devname="FGT 60F" msg="login failed"` ->
    {date: '2026-11-21', devname: 'FGT 60F', msg: 'login failed'}

    `pair_sep` có giá trị thì tách theo nó trước (`SHA256=ab,MD5=cd` với ",").
    Khoá lặp lại: giữ lần đầu.
    """
    out: dict[str, str] = {}
    if pair_sep:
        sep = "\t" if pair_sep in {"\\t", "tab"} else pair_sep
        for part in text.split(sep):
            k, eq, v = part.partition(kv_sep)
            if eq and k.strip():
                out.setdefault(k.strip(), _strip_quotes(v))
        return out
    rx = _QKV_CACHE.get(kv_sep)
    if rx is None:
        rx = re.compile(
            r'(?:^|(?<=[\s,;]))([A-Za-z_@][\w.\-@\[\]]*)' + re.escape(kv_sep)
            + r'("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^\s"\']*)')
        _QKV_CACHE[kv_sep] = rx
    for m in rx.finditer(text):
        v = m.group(2)
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].replace('\\"', '"')
        out.setdefault(m.group(1), v)
    return out


# ══════════════════════════════════════════════════════════════════════
# DERIVE — trích trường mới từ trường thô (chạy trước `map`)
# ══════════════════════════════════════════════════════════════════════
def apply_derive(steps, compiled: list, fields: dict[str, str]) -> set[str]:
    """Chạy các bước `derive`, ghi thêm vào `fields`. Trả tập trường nguồn đã dùng.

    Trường nguồn chỉ tính là "đã dùng" khi bước đó sinh ra được ít nhất một
    trường — để không mất nó khỏi extra_fields khi trích hỏng.
    """
    import json

    used: set[str] = set()
    for step, rx in zip(steps, compiled):
        if step.when is not None and not _eval_condition(step.when, fields):
            continue
        if step.unprefix:
            pre = step.from_
            for k in [k for k in fields if k.startswith(pre) and len(k) > len(pre)]:
                fields.setdefault(f"{step.prefix}{k[len(pre):]}", fields[k])
                used.add(k)      # bản có tiền tố không vào extra_fields lần nữa
            continue
        src = fields.get(step.from_, "")
        if not src:
            continue
        new: dict[str, Any] = {}
        if rx is not None:
            m = rx.search(src)
            if m:
                new = {k: v for k, v in m.groupdict().items() if v is not None}
        elif step.kv is not None:
            new = split_kv(src, step.kv.pair_sep, step.kv.kv_sep)
        elif step.csv is not None:
            import csv as _csv
            try:
                cells = next(_csv.reader([src], delimiter=step.csv.delimiter))
            except (_csv.Error, StopIteration):
                cells = []
            new = {name: val for name, val in zip(step.csv.names, cells)
                   if name and name != "_" and val != ""}
        elif step.json_:
            try:
                val = json.loads(src)
            except (ValueError, TypeError):
                val = None
            if isinstance(val, dict):
                new = {k: _to_str(v) for k, v in flatten(val).items()}
        if new:
            used.add(step.from_)
            for k, v in new.items():
                fields.setdefault(f"{step.prefix}{k}", "" if v is None else str(v))
    return used


# ══════════════════════════════════════════════════════════════════════
# WINDOWS EVENT XML
# ══════════════════════════════════════════════════════════════════════
_EVENT_RE = re.compile(r"<Event[\s>].*?</Event>", re.DOTALL)


def xml_records(text: str) -> list[dict[str, str]]:
    """Bóc từng <Event> trong file Event Viewer ("Save as XML") / wevtutil.

    Trải phẳng: văn bản của phần tử -> `Tag`, thuộc tính -> `Tag.Attr`
    (`TimeCreated.SystemTime`, `Provider.Name`), còn <Data Name="X">v</Data> của
    EventData -> `X`. Tách bằng regex để mẫu bị cắt giữa chừng (500 dòng đầu)
    chỉ mất sự kiện cuối chứ không hỏng cả file.

    An toàn: từ chối DOCTYPE/ENTITY (tấn công mở rộng thực thể).
    """
    import xml.etree.ElementTree as ET

    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise MappingError("XML có khai báo DOCTYPE/ENTITY — không chấp nhận.")

    def tag(e) -> str:
        return e.tag.rsplit("}", 1)[-1]

    out: list[dict[str, str]] = []
    for chunk in _EVENT_RE.findall(text):
        try:
            root = ET.fromstring(chunk)
        except ET.ParseError:
            continue
        rec: dict[str, str] = {}
        for el in root.iter():
            t = tag(el)
            if t == "Event":
                continue
            if t == "Data" and el.get("Name"):
                rec[el.get("Name")] = (el.text or "").strip()
                continue
            txt = (el.text or "").strip()
            if txt and len(el) == 0:
                rec[t] = txt
            for a, v in el.attrib.items():
                rec[f"{t}.{a.rsplit('}', 1)[-1]}"] = v
        if rec:
            out.append(rec)
    return out


def run_xml(rule: MappingRule, lines, year_hint: int | None = None):
    """Chạy quy tắc trên Windows Event XML (mỗi <Event> thành một bản ghi)."""
    text = "\n".join(str(x).rstrip("\r\n") for x in lines)
    return run_records(rule, xml_records(text), year_hint)


# ══════════════════════════════════════════════════════════════════════
# TRẢI PHẲNG JSON — định nghĩa DUY NHẤT, detect.py dùng lại
# ══════════════════════════════════════════════════════════════════════
FLATTEN_DEPTH = 8


def flatten(obj: dict[str, Any], prefix: str = "",
            depth: int = FLATTEN_DEPTH) -> dict[str, Any]:
    """Trải phẳng object lồng nhau thành khoá có dấu chấm.

    {"alert": {"signature": "X"}} -> {"alert.signature": "X"}

    Mảng và object quá độ sâu được giữ thành chuỗi JSON hợp lệ (không phải
    repr Python) để vẫn đọc lại / giải mã tiếp được bằng `derive: json`.
    Bước dò và bước nạp PHẢI dùng chung hàm này — nếu không, tên trường người
    dùng thấy lúc dò sẽ không tồn tại lúc nạp.
    """
    import json

    out: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v and depth > 0:
            out.update(flatten(v, f"{key}.", depth - 1))
        elif isinstance(v, (dict, list)):
            out[key] = json.dumps(v, ensure_ascii=False, default=str)
        else:
            out[key] = v
    return out


def _to_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        import json
        return json.dumps(v, ensure_ascii=False, default=str)
    return str(v)


class Parser:
    def __init__(self, rule: MappingRule):
        self.rule = rule
        # VERBOSE chỉ bật cho regex NHIỀU DÒNG — xem PatternSpec để biết vì
        # sao. Bật cho regex một dòng thì mọi dấu cách bị bỏ qua và mẫu không
        # khớp dòng nào, mà báo cáo chỉ nói "bóc được 0%".
        # Log nhiều dòng: một sự kiện chứa "\n", nên `.` phải khớp cả xuống dòng
        # — không thì `(?P<msg>.*)$` dừng ở dòng đầu và không khớp.
        extra = re.DOTALL if rule.parse.multiline else 0
        self.patterns = [
            (p.name, re.compile(p.regex.strip(),
                                (re.VERBOSE if p.dung_verbose else 0) | extra))
            for p in rule.parse.patterns
        ]

    def parse_line(self, line: str, line_number: int) -> ParsedRow | None:
        fmt = self.rule.parse.format
        if fmt == "text":
            # Thử LẦN LƯỢT từng mẫu. Đây là cách xử lý cùng loại log nhưng
            # khác định dạng giữa các máy (Apache combined vs common).
            for name, rx in self.patterns:
                m = rx.search(line)
                if m:
                    vals = {k: (v or "") for k, v in m.groupdict().items()}
                    # Truong ao: cho phep YAML viet `message: {from: _raw}` de
                    # giu nguyen dong log goc cho con nguoi doc.
                    vals["_raw"] = line
                    vals["_line"] = str(line_number)
                    vals["_pattern"] = name
                    # CEF/LEEF: bung phần `khoá=giá trị` thành trường riêng,
                    # không đè lên nhóm regex đã bắt.
                    for g in self.rule.parse.kv_fields:
                        for k, v in expand_kv(vals.pop(g, ""),
                                              self.rule.parse.kv_sep).items():
                            vals.setdefault(k, v)
                    return ParsedRow(vals, name, line, line_number)
            return None
        raise MappingError(f"parse_line không dùng được cho format '{fmt}'")

    def parse_record(self, rec: dict[str, Any], line_number: int) -> ParsedRow:
        """Nguồn JSONL/CSV/XML: trường đã có tên — trải phẳng rồi đổi sang chuỗi.

        ĐÃ VẤP: trước đây chỉ `str(v)`, không trải phẳng. Bước dò (detect.py) thì
        trải phẳng, nên người dùng thấy và ánh xạ `alert.signature` — nhưng lúc
        nạp thật khoá đó không tồn tại, cột ra rỗng, còn `extra_fields['alert']`
        là repr Python chứ không phải JSON. Không có lỗi nào được báo.
        """
        import json as _json
        flat = {k: _to_str(v) for k, v in flatten(rec).items()}
        flat["_raw"] = _json.dumps(rec, ensure_ascii=False, default=str)
        flat["_line"] = str(line_number)
        flat["_pattern"] = "direct"
        return ParsedRow(flat, "direct", flat["_raw"], line_number)


# ══════════════════════════════════════════════════════════════════════
# BƯỚC 2 — ÁP QUY TẮC
# ══════════════════════════════════════════════════════════════════════

def _eval_condition(cond: Condition, fields: dict[str, str]) -> bool:
    v = fields.get(cond.field, "")
    op = cond.op
    if op == "empty":
        return v == ""
    if op == "not_empty":
        return v != ""
    if op == "eq":
        return v == cond.value
    if op == "neq":
        return v != cond.value
    if op == "contains":
        return str(cond.value) in v
    if op == "startswith":
        return v.startswith(str(cond.value))
    if op == "in":
        return v in (cond.value or [])
    raise MappingError(f"phép so sánh không hỗ trợ: {op}")


def _apply_rules(rules: list[Rule], fields: dict[str, str]) -> str:
    for r in rules:
        if r.when is None or _eval_condition(r.when, fields):
            return r.then
    return ""


_NULL_WORDS = {"-", "n/a", "null", "(null)"}


def _apply_transform(value: str, names: list[str]) -> str:
    for t in names:
        if t == "lower":
            value = value.lower()
        elif t == "upper":
            value = value.upper()
        elif t == "trim":
            value = value.strip()
        elif t == "strip_domain":
            # 'CORP\\admin' -> 'admin';  'admin@corp.vn' -> 'admin'
            value = value.split("\\")[-1].split("@")[0]
        elif t == "null_dash":
            # Giá trị "không áp dụng" mà thiết bị ghi thành chữ: Windows "-",
            # FortiGate "N/A", nhiều nơi "(null)". Coi là rỗng — đừng để "n/a"
            # thành tài khoản bị dò mật khẩu nhiều nhất.
            value = "" if value.strip().lower() in _NULL_WORDS else value
        elif t == "first_public_ip":
            # Chuỗi X-Forwarded-For "10.0.0.2, 10.0.0.1, 67.43.156.14": IP CÔNG
            # CỘNG đầu tiên là máy khách gốc (các IP nội bộ là proxy). Không có
            # IP công cộng nào thì lấy IP đầu tiên.
            ips = [normalize_ip(x) for x in re.split(r"[,\s]+", value.strip('" ')) if x]
            ips = [x for x in ips if x]
            pub = [x for x in ips if ipaddress.ip_address(x).is_global]
            value = (pub or ips or [""])[0]
        elif t == "plus_to_space":
            # IIS W3C (và query-string) mã hoá dấu cách thành "+".
            value = value.replace("+", " ")
        elif t == "basename":
            value = value.replace("\\", "/").rstrip("/").split("/")[-1]
    return value


def _parse_time(value: str, fmt: str, year: int,
                tz: str | None = None) -> dt.datetime | None:
    """Xem app/data/mapping/timeparse.py — nơi duy nhất biết các kiểu giờ."""
    from app.data.mapping.timeparse import parse_time
    return parse_time(value, fmt, year, tz)


def normalize_ip(value: Any) -> str | None:
    """IP dạng chữ chuẩn hoá, IPv4 hoặc IPv6. Không phải IP thì None.

    - `::ffff:10.0.0.5` (Windows hay ghi) là IPv4 bọc trong IPv6 -> `10.0.0.5`.
    - `[2001:db8::1]` (dạng có ngoặc vuông) và `fe80::1%eth0` (kèm zone) được nhận.
    - IPv6 được viết lại dạng rút gọn chuẩn để cùng một địa chỉ ra cùng chuỗi.
    """
    if value is None:
        return None
    s = str(value).strip().strip("[]")
    if not s or s == "-":
        return None
    s = s.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ip)


# Cột IP có kiểu -> cột chữ đi kèm (ECS source.address).
IP_ADDRESS_COLUMNS = {"source_ip": "source_address",
                      "destination_ip": "destination_address"}


def _to_int(value: Any) -> int:
    """Số nguyên, nhận cả hex `0x344` (Windows ghi ProcessId, LogonId dạng hex)."""
    v = str(value).strip()
    if v[:2].lower() == "0x":
        return int(v, 16)
    return int(float(v))


def _cast(value: Any, target: str) -> Any:
    """Ép kiểu. Hỏng thì trả None — KHÔNG bịa giá trị mặc định.

    Đây là bản vá trực tiếp cho lỗi ở services/ingestion/sysmon_loader.py:37-47,
    chỗ lấy "0.0.0.0" làm IP mặc định khi thiếu. Nếu giữ, 0.0.0.0 sẽ thành IP
    tấn công nhiều nhất trong mọi bảng thống kê.
    """
    if value is None:
        return None
    if target == "str":
        return value if isinstance(value, str) else str(value)
    if isinstance(value, str) and value.strip() == "":
        return None
    try:
        if target in {"int", "uint32", "uint64"}:
            return _to_int(value)
        if target == "uint16":
            n = _to_int(value)
            return n if 0 <= n <= 65535 else None
        if target == "float":
            return float(value)
        if target == "bool":
            return str(value).strip().lower() in {"1", "true", "yes", "y"}
        if target == "ipv4":
            ip = normalize_ip(value)
            return ip if ip and ":" not in ip else None
        if target == "ip":
            return normalize_ip(value)
        if target == "datetime":
            return value if isinstance(value, dt.datetime) else None
    except (ValueError, TypeError, ipaddress.AddressValueError):
        return None
    return value


def _fill_missing(row: dict[str, Any]) -> dict[str, Any]:
    """Điền các cột canonical mà nguồn này không có, để MỌI nguồn ra cùng hình dạng.

    Không nguồn nào lấp quá một nửa trong 57 cột — log Linux không có tiến
    trình Windows, log web không có tài khoản. Đó là bình thường: bộ cột chung
    là HỢP của nhiều loại log, không phải giao.

    Nhưng đầu ra phải đồng nhất thì mới UNION và nạp chung một bảng được. Quy
    ước điền theo đúng DDL: cột chữ dùng '' nghĩa là "nguồn này không có khái
    niệm đó", còn IP và số đo để None vì 0.0.0.0 và 0 là giá trị hợp lệ.
    """
    from app.data.schema import COLUMNS

    for c in COLUMNS:
        if c.name in row:
            continue
        if c.is_map:
            row[c.name] = {}
        elif c.nullable:
            row[c.name] = None
        elif c.ch_type.startswith("LowCardinality(String)") or c.ch_type == "String":
            row[c.name] = ""
        elif c.name == "ingested_at":
            row[c.name] = dt.datetime.now(dt.timezone.utc)
        else:
            row[c.name] = None
    return row


def effective_type(column: str, declared: str) -> str:
    """Kiểu ép thật sự cho một cột: theo YAML, hoặc theo KIỂU CỘT nếu YAML để `str`.

    ĐÃ VẤP: giao diện không gửi kiểu, nên YAML sinh từ bảng ánh xạ có
    `source_ip: {from: srcip}` không kèm `type: ipv4`. Giá trị vào ClickHouse
    là chuỗi; gặp một IPv6 thì cả mẻ INSERT hỏng, gặp "443" ở cột UInt16 thì
    tuỳ thư viện. Kiểu của cột đích đã khai báo trong schema.py — dùng nó.
    """
    from app.data.schema import BY_NAME
    col = BY_NAME.get(column)
    # B12: cột IP là IPv6, nhận cả hai họ. Mẫu cũ ghi `type: ipv4` vẫn đúng —
    # nhưng KHÔNG được vứt IPv6 thành NULL nữa.
    if col is not None and "IPv6" in col.ch_type and declared in ("str", "ipv4"):
        return "ip"
    if declared != "str" or col is None:
        return declared
    t = col.ch_type
    for key, cast in (("IPv4", "ipv4"), ("DateTime", "datetime"),
                      ("UInt16", "uint16"), ("UInt32", "uint32"),
                      ("UInt64", "uint64"), ("Float", "float")):
        if key in t:
            return cast
    return declared


class Mapper:
    def __init__(self, rule: MappingRule, year_hint: int | None = None):
        self.rule = rule
        self._seen_ids: dict[str, int] = {}
        self.year = year_hint or dt.datetime.now(dt.timezone.utc).year
        self.stats = MappingStats()
        self._types = {c: effective_type(c, sp.type) for c, sp in rule.map.items()}
        self._derive_rx = [re.compile(s.regex) if s.regex is not None else None
                           for s in rule.derive]

    def map_row(self, row: ParsedRow) -> dict[str, Any]:
        out: dict[str, Any] = {}
        used: set[str] = set()
        if self.rule.derive:
            used |= apply_derive(self.rule.derive, self._derive_rx, row.fields)

        for column, spec in self.rule.map.items():
            target = self._types[column]
            # Thử nguồn chính, rồi lần lượt các `fallback` khi ra rỗng/hỏng.
            # FortiGate: `eventtime` (epoch) có ở bản mới, bản cũ chỉ có
            # `date` + `time` — một cột, hai cách lấy.
            cast, value, bad = None, None, None
            cur = spec
            while cur is not None:
                c, v, consumed, b = self._resolve(cur, row.fields, target)
                used |= consumed
                if bad is None:
                    bad = b
                if v not in (None, "") and value in (None, ""):
                    value = v
                if c not in (None, ""):
                    cast, value = c, v
                    break
                cur = cur.fallback
            if cast is None and target == "str":
                cast = ""

            addr_col = IP_ADDRESS_COLUMNS.get(column)
            addr = normalize_ip(value) if addr_col else None
            if addr_col and addr_col not in self.rule.map:
                out[addr_col] = addr or ""
            if addr and ":" in addr:
                # Đếm IPv6 để báo cáo (trước B12 chúng bị NULL ở cột IP).
                self.stats.ipv6[column] = self.stats.ipv6.get(column, 0) + 1
            if cast is None and bad is not None:
                # ĐÃ VẤP: giờ đọc hỏng trước đây KHÔNG được đếm, nên chạy thử
                # chỉ báo "timestamp rỗng" mà không nói vì sao. Đếm kèm mẫu.
                self.stats.cast_failures[column] = (
                    self.stats.cast_failures.get(column, 0) + 1)
                self.stats.cast_samples.setdefault(column, str(bad)[:80])
            out[column] = cast

        # Nguồn quan sát: khai báo một lần ở đầu file, khỏi lặp trong `map`.
        obs = self.rule.observer
        out.setdefault("observer_vendor", obs.vendor)
        out.setdefault("observer_product", obs.product)
        out.setdefault("observer_type", obs.type)
        out["source_system"] = self.rule.id
        out["mapping_rule_version"] = self.rule.version
        out["parser_version"] = f"{self.rule.id}-v{self.rule.version}"

        out["extra_fields"] = self._extra(row.fields, used)
        out["event_id"] = self._event_id(out)
        return _fill_missing(out)

    def _resolve(self, spec: FieldSpec, fields: dict[str, str], target: str):
        """Một nguồn giá trị -> (giá trị đã ép, giá trị thô, trường đã dùng,
        giá trị thô bị hỏng hoặc None)."""
        value, consumed = self._build(spec, fields)
        raw = value
        if target == "datetime" and isinstance(value, str):
            value = _parse_time(value, spec.parse or "iso8601", self.year,
                                spec.timezone)
        cast = _cast(value, target)
        bad = raw if (cast is None and raw not in (None, "")
                      and str(raw).strip() != "-") else None
        return cast, raw, consumed, bad

    def _build(self, spec: FieldSpec, fields: dict[str, str]) -> tuple[Any, set[str]]:
        consumed: set[str] = set()

        if spec.const is not None:
            return spec.const, consumed
        if spec.rules is not None:
            for r in spec.rules:
                if r.when is not None:
                    consumed.add(r.when.field)
            return _apply_rules(spec.rules, fields), consumed
        if spec.concat is not None:
            parts = []
            for token in spec.concat:
                if token.startswith("'") and token.endswith("'"):
                    parts.append(token[1:-1])       # hằng chuỗi
                else:
                    parts.append(fields.get(token, ""))
                    consumed.add(token)
            value = "".join(parts)
            # Ghép rồi tra bảng: suy một giá trị từ HAI trường, ví dụ Zeek
            # local_orig/local_resp -> internal|outbound|inbound|external.
            if spec.lookup is not None:
                value = spec.lookup.get(value, spec.default if spec.default is not None else "")
            if spec.transform:
                value = _apply_transform(value, spec.transform)
            return value, consumed

        # spec.from_
        consumed.add(spec.from_)
        value = fields.get(spec.from_, "")
        if spec.lookup is not None:
            value = spec.lookup.get(value, spec.default if spec.default is not None else "")
        if spec.transform:
            value = _apply_transform(value, spec.transform)
        return value, consumed

    def _extra(self, fields: dict[str, str], used: set[str]) -> dict[str, str]:
        cfg = self.rule.extra_fields
        if cfg.mode == "none":
            return {}
        if cfg.mode == "explicit":
            keys = [k for k in cfg.include if k in fields]
        else:
            keys = [k for k in fields
                    if k not in used and fields[k] != "" and not k.startswith("_")]
        return {f"{cfg.prefix}{k}": fields[k] for k in keys}

    def _event_id(self, mapped: dict[str, Any]) -> str:
        parts = []
        for f in self.rule.event_id.fields:
            v = mapped.get(f)
            if isinstance(v, dt.datetime):
                v = v.isoformat()
            parts.append("" if v is None else str(v))
        base = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]
        # Hai sự kiện GIỐNG HỆT nhau trong cùng một file (cùng giây, cùng IP,
        # cùng request) là chuyện bình thường với log thật. Lần xuất hiện thứ n
        # được đánh số để mã vẫn duy nhất, và vẫn TẤT ĐỊNH: nạp lại cùng file
        # ra đúng các mã cũ, nên chế độ "thêm vào" vẫn nhận ra sự kiện đã có.
        n = self._seen_ids.get(base, 0)
        self._seen_ids[base] = n + 1
        if n == 0:
            return base
        return hashlib.sha256(f"{base}#{n}".encode("utf-8")).hexdigest()[:32]


# ══════════════════════════════════════════════════════════════════════
# CHẠY CẢ FILE
# ══════════════════════════════════════════════════════════════════════

def group_multiline(lines, cfg):
    """Gộp dòng thành sự kiện: dòng khớp `cfg.start` mở sự kiện mới, dòng khác
    nối vào sự kiện đang mở. Trả (số dòng đầu của sự kiện, nội dung).

    Dòng tiếp nối ở ĐẦU file (chưa có sự kiện nào để nối) đứng riêng, để rơi
    vào danh sách "không bóc được" chứ không bị vứt. Một sự kiện quá
    `max_lines` dòng bị cắt sang sự kiện mới — chặn một file lỗi không có dòng
    bắt đầu nào gộp cả triệu dòng vào một bản ghi.
    """
    start = re.compile(cfg.start)
    cur: list[str] = []
    cur_n = 0
    for n, raw in enumerate(lines, 1):
        line = str(raw).rstrip("\r\n")
        if not line.strip() and not cur:
            continue
        if start.search(line) or not cur or len(cur) >= cfg.max_lines:
            if cur:
                yield cur_n, "\n".join(cur)
            cur, cur_n = [line], n
        else:
            cur.append(line)
    if cur:
        yield cur_n, "\n".join(cur)


def _accept(rule: MappingRule, mapper: "Mapper", row: dict[str, Any], n: int,
            raw: str, rows: list, unparsed: list) -> None:
    """Nhận một bản ghi đã ánh xạ — hoặc đưa nó vào danh sách "không bóc được".

    Bản ghi KHÔNG có thời gian không nạp được (timestamp là khoá phân vùng).
    Trước đây nó đi tiếp và một phép kiểm cứng chặn CẢ FILE — một dòng rác
    trong một triệu dòng là không nạp được gì. Nay nó được xử lý như dòng
    không khớp mẫu: giữ lại để soi (kèm lý do), tính vào tỉ lệ bóc tách, và
    ngưỡng `parse_rate` của quy tắc quyết định có nạp phần còn lại hay không.
    """
    if row.get("timestamp") is None:
        mapper.stats.unparsed += 1
        mapper.stats.no_timestamp += 1
        if rule.parse.on_no_match == "error":
            raise MappingError(f"dòng {n} không đọc được thời gian: {raw[:100]}")
        if rule.parse.on_no_match == "keep_unparsed":
            unparsed.append((n, f"[không đọc được thời gian] {raw}"))
        return
    mapper.stats.parsed += 1
    rows.append(row)


def run_text(rule: MappingRule, lines, year_hint: int | None = None):
    """Chạy quy tắc trên một chuỗi dòng log text.

    Trả về (danh sách bản ghi đã ánh xạ, danh sách dòng không bóc được, thống kê).
    Dòng không khớp mẫu nào được GIỮ LẠI để soi, không vứt im lặng.
    """
    parser = Parser(rule)
    mapper = Mapper(rule, year_hint)
    rows: list[dict[str, Any]] = []
    unparsed: list[tuple[int, str]] = []

    events = (group_multiline(lines, rule.parse.multiline)
              if rule.parse.multiline else enumerate(lines, 1))
    skip = rule.parse.skip_prefix
    for n, line in events:
        line = line.rstrip("\r\n")
        if not line.strip() or (skip and line.startswith(skip)):
            continue
        mapper.stats.total += 1
        parsed = parser.parse_line(line, n)
        if parsed is None:
            mapper.stats.unparsed += 1
            if rule.parse.on_no_match == "error":
                raise MappingError(f"dòng {n} không khớp mẫu nào: {line[:100]}")
            if rule.parse.on_no_match == "keep_unparsed":
                unparsed.append((n, line))
            continue
        mapper.stats.pattern_hits[parsed.pattern_name] = (
            mapper.stats.pattern_hits.get(parsed.pattern_name, 0) + 1)
        _accept(rule, mapper, mapper.map_row(parsed), n, line, rows, unparsed)

    return rows, unparsed, mapper.stats


_ZEEK_EMPTY = {"-", "(empty)"}


def _delimiter_of(rule: MappingRule) -> str:
    d = rule.parse.delimiter
    if not d:
        return "\t" if rule.parse.format == "tsv" else ","
    return "\t" if d in {"\\t", "tab", "TAB"} else d


def read_delimited(rule: MappingRule, lines):
    """Đọc CSV/TSV thành (tiêu đề, [(số_dòng, bản_ghi | None, dòng_thô)]).

    Dùng module `csv` thật (ngoặc kép, dấu phân cách nằm trong giá trị, dòng
    bị ngắt trong ngoặc) thay vì tách theo dấu phẩy. Hai biến thể đặc biệt:

      - BOM UTF-8 ở đầu file (Excel hay thêm) được bỏ.
      - Zeek: các dòng `#separator`, `#fields`, `#types`... — tên cột lấy từ
        `#fields`, dòng `#` còn lại bỏ qua, và `-`/`(empty)` nghĩa là rỗng.

    Dòng có số cột khác tiêu đề trả về bản ghi None để người gọi đưa vào danh
    sách "không bóc được" — không ghép bừa, không vứt im lặng.
    """
    import csv
    import io

    delim = _delimiter_of(rule)
    text = "\n".join(str(x).rstrip("\r\n") for x in lines).lstrip("\ufeff")
    zeek_header: list[str] | None = None
    body: list[str] = []
    for ln in text.split("\n"):
        if ln.startswith("#fields"):
            # Zeek thật tách bằng TAB; file viết tay có khi dùng dấu cách.
            parts = ln.split(delim)[1:]
            zeek_header = parts if len(parts) > 1 else ln.split()[1:]
        elif ln.startswith("#"):
            continue
        else:
            body.append(ln)
    zeek = zeek_header is not None

    reader = csv.reader(io.StringIO("\n".join(body)), delimiter=delim,
                        quotechar='"', skipinitialspace=False)
    out: list[tuple[int, dict[str, str] | None, str]] = []
    header = zeek_header
    n = 0
    for row in reader:
        n += 1
        if not row or all(c == "" for c in row):
            continue
        if header is None:
            if rule.parse.has_header:
                header = [h.strip() for h in row]
                continue
            header = [f"col{i + 1}" for i in range(len(row))]
        raw = delim.join(row)
        if len(row) != len(header):
            out.append((n, None, raw))
            continue
        rec = dict(zip(header, (("" if zeek and v in _ZEEK_EMPTY else v)
                                for v in row)))
        out.append((n, rec, raw))
    return header or [], out


def run_delimited(rule: MappingRule, lines, year_hint: int | None = None):
    """Chạy quy tắc trên CSV/TSV. Trả (bản ghi, dòng không bóc được, thống kê)."""
    parser = Parser(rule)
    mapper = Mapper(rule, year_hint)
    rows: list[dict[str, Any]] = []
    unparsed: list[tuple[int, str]] = []
    _, recs = read_delimited(rule, lines)
    for n, rec, raw in recs:
        mapper.stats.total += 1
        if rec is None:
            mapper.stats.unparsed += 1
            if rule.parse.on_no_match == "error":
                raise MappingError(f"dòng {n} sai số cột: {raw[:100]}")
            if rule.parse.on_no_match == "keep_unparsed":
                unparsed.append((n, raw))
            continue
        _accept(rule, mapper, mapper.map_row(parser.parse_record(rec, n)),
                n, raw, rows, unparsed)
    return rows, unparsed, mapper.stats


def unwrap_records(value: Any) -> list:
    """Một giá trị JSON ở đầu file -> danh sách bản ghi.

    Ba dạng: mảng `[{..}, {..}]`; object đơn `{..}`; và VỎ BỌC — object có
    đúng một khoá mà giá trị là mảng object: CloudTrail tải từ S3
    (`{"Records": [...]}`), xuất từ nhiều SIEM (`{"events": [...]}`). Không
    bóc vỏ thì cả file thành MỘT bản ghi với một trường chuỗi JSON khổng lồ.
    """
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and len(value) == 1:
        inner = next(iter(value.values()))
        if isinstance(inner, list) and inner and all(isinstance(x, dict) for x in inner):
            return inner
    return [value]


def decode_json_records(records) -> list:
    """Dòng chữ JSONL / JSON nhiều dòng / mảng / vỏ bọc -> danh sách object."""
    import json

    records = list(records)
    if not (records and all(isinstance(rec, str) for rec in records)):
        return records
    text = "\n".join(records).lstrip("\ufeff \t\r\n")
    decoder = json.JSONDecoder()
    decoded: list[dict[str, Any]] = []
    pos = 0
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            break
        try:
            value, pos = decoder.raw_decode(text, pos)
        except json.JSONDecodeError as e:
            raise MappingError(
                f"JSON record không hợp lệ gần vị trí {e.pos}: {e.msg}"
            ) from None
        for value in unwrap_records(value):
            if not isinstance(value, dict):
                raise MappingError(
                    f"JSON record phải là object, không phải "
                    f"{type(value).__name__}")
            decoded.append(value)
    return decoded


def preview_fields(parse, derive: list, lines, limit: int = 500
                   ) -> tuple[list[dict[str, str]], int]:
    """Trường THÔ mà bộ máy nạp sẽ thấy (sau bóc + derive), trên vài trăm dòng.

    Giao diện gọi hàm này khi người dùng thêm bước derive / multiline, để bảng
    ánh xạ hiện ĐÚNG những trường sẽ có lúc nạp. Dùng chính Parser,
    group_multiline, read_delimited, apply_derive — không có bản dò riêng nào
    để lệch với bản nạp (bẫy 4).

    Trả (bản ghi, số sự kiện đã xét).
    """
    from types import SimpleNamespace

    rule = SimpleNamespace(parse=parse, derive=derive)
    parser = Parser(rule)
    compiled = [re.compile(s.regex) if s.regex is not None else None for s in derive]
    data = [str(x).rstrip("\r\n") for x in lines]
    rows: list[dict[str, str]] = []
    total = 0
    fmt = parse.format
    head = next((x.lstrip("\ufeff \t") for x in data if x.strip()), "")
    if fmt in ("jsonl", "xml"):
        fmt = "xml" if head.startswith("<") else "jsonl"

    if fmt == "jsonl":
        parsed = [parser.parse_record(r, n)
                  for n, r in enumerate(decode_json_records(data)[:limit], 1)]
        total = len(parsed)
    elif fmt == "xml":
        parsed = [parser.parse_record(r, n)
                  for n, r in enumerate(xml_records("\n".join(data))[:limit], 1)]
        total = len(parsed)
    elif fmt in ("csv", "tsv"):
        _, recs = read_delimited(rule, data[:limit + 20])
        total = len(recs)
        parsed = [parser.parse_record(r, n) for n, r, _ in recs if r is not None]
    else:
        events = (group_multiline(data, parse.multiline) if parse.multiline
                  else enumerate(data, 1))
        parsed = []
        for n, line in events:
            if not line.strip() or (parse.skip_prefix and line.startswith(parse.skip_prefix)):
                continue
            total += 1
            if total > limit:
                total -= 1
                break
            p = parser.parse_line(line, n)
            if p is not None:
                parsed.append(p)
    for p in parsed:
        if derive:
            apply_derive(derive, compiled, p.fields)
        rows.append({k: v for k, v in p.fields.items() if not k.startswith("_")})
    return rows, total


def run_records(rule: MappingRule, records, year_hint: int | None = None):
    """Chạy quy tắc trên nguồn JSONL/CSV (trường đã có sẵn tên)."""
    parser = Parser(rule)
    mapper = Mapper(rule, year_hint)
    records = decode_json_records(records)
    rows: list[dict[str, Any]] = []
    unparsed: list[tuple[int, str]] = []
    for n, rec in enumerate(records, 1):
        if not isinstance(rec, dict):
            raise MappingError(
                f"dòng JSONL {n} phải là object JSON, "
                f"không phải {type(rec).__name__}")
        mapper.stats.total += 1
        parsed = parser.parse_record(rec, n)
        _accept(rule, mapper, mapper.map_row(parsed), n, parsed.raw_line,
                rows, unparsed)
    return rows, unparsed, mapper.stats
