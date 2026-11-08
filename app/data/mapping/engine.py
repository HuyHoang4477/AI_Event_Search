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

# Định dạng thời gian của syslog BSD không có năm: "Mar  7 03:12:41".
_SYSLOG_BSD = "%b %d %H:%M:%S"
_APACHE_CLF = "%d/%b/%Y:%H:%M:%S %z"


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


class Parser:
    def __init__(self, rule: MappingRule):
        self.rule = rule
        # VERBOSE chỉ bật cho regex NHIỀU DÒNG — xem PatternSpec để biết vì
        # sao. Bật cho regex một dòng thì mọi dấu cách bị bỏ qua và mẫu không
        # khớp dòng nào, mà báo cáo chỉ nói "bóc được 0%".
        self.patterns = [
            (p.name, re.compile(p.regex.strip(),
                                re.VERBOSE if p.dung_verbose else 0))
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
        """Nguồn JSONL/CSV: trường đã có sẵn tên, chỉ cần đổi hết sang chuỗi."""
        flat = {k: ("" if v is None else str(v)) for k, v in rec.items()}
        import json as _json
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
            # Windows ghi "-" cho trường không áp dụng; coi là rỗng, đừng đếm "-" thành một tài khoản.
            value = "" if value.strip() == "-" else value
        elif t == "basename":
            value = value.replace("\\", "/").rstrip("/").split("/")[-1]
    return value


def _parse_time(value: str, fmt: str, year: int) -> dt.datetime | None:
    v = value.strip()
    if not v:
        return None
    try:
        if fmt == "syslog_bsd":
            # Agent đã chuẩn hoá: ISO 8601 -> dùng thẳng, quy về UTC.
            if len(v) >= 20 and v[:4].isdigit() and v[4] == "-":
                t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
                if t.tzinfo is None:
                    return t.replace(tzinfo=dt.timezone.utc)
                return t.astimezone(dt.timezone.utc)
            # Không có năm trong dòng log -> phải suy ra từ ngoài.
            t = dt.datetime.strptime(v, _SYSLOG_BSD)
            return t.replace(year=year, tzinfo=dt.timezone.utc)
        if fmt == "iso8601":
            return dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        if fmt == "epoch":     # nhận cả phần thập phân (Zeek: 1709780712.123456)
            return dt.datetime.fromtimestamp(float(v), dt.timezone.utc)
        if fmt == "epoch_ms":
            return dt.datetime.fromtimestamp(float(v) / 1000, dt.timezone.utc)
        if fmt == "apache_clf":
            return dt.datetime.strptime(v, _APACHE_CLF)
    except (ValueError, OverflowError, OSError):
        return None
    return None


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
            return int(float(value))
        if target == "uint16":
            n = int(float(value))
            return n if 0 <= n <= 65535 else None
        if target == "float":
            return float(value)
        if target == "bool":
            return str(value).strip().lower() in {"1", "true", "yes", "y"}
        if target == "ipv4":
            return str(ipaddress.IPv4Address(str(value).strip()))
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


class Mapper:
    def __init__(self, rule: MappingRule, year_hint: int | None = None):
        self.rule = rule
        self._seen_ids: dict[str, int] = {}
        self.year = year_hint or dt.datetime.now(dt.timezone.utc).year
        self.stats = MappingStats()

    def map_row(self, row: ParsedRow) -> dict[str, Any]:
        out: dict[str, Any] = {}
        used: set[str] = set()

        for column, spec in self.rule.map.items():
            value, consumed = self._build(spec, row.fields)
            used |= consumed
            if spec.type == "datetime" and isinstance(value, str):
                value = _parse_time(value, spec.parse or "iso8601", self.year)
            cast = _cast(value, spec.type)
            if cast is None and value not in (None, ""):
                self.stats.cast_failures[column] = (
                    self.stats.cast_failures.get(column, 0) + 1)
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
            return "".join(parts), consumed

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

def run_text(rule: MappingRule, lines, year_hint: int | None = None):
    """Chạy quy tắc trên một chuỗi dòng log text.

    Trả về (danh sách bản ghi đã ánh xạ, danh sách dòng không bóc được, thống kê).
    Dòng không khớp mẫu nào được GIỮ LẠI để soi, không vứt im lặng.
    """
    parser = Parser(rule)
    mapper = Mapper(rule, year_hint)
    rows: list[dict[str, Any]] = []
    unparsed: list[tuple[int, str]] = []

    for n, line in enumerate(lines, 1):
        line = line.rstrip("\n")
        if not line.strip():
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
        mapper.stats.parsed += 1
        mapper.stats.pattern_hits[parsed.pattern_name] = (
            mapper.stats.pattern_hits.get(parsed.pattern_name, 0) + 1)
        rows.append(mapper.map_row(parsed))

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
        mapper.stats.parsed += 1
        rows.append(mapper.map_row(parser.parse_record(rec, n)))
    return rows, unparsed, mapper.stats


def run_records(rule: MappingRule, records, year_hint: int | None = None):
    """Chạy quy tắc trên nguồn JSONL/CSV (trường đã có sẵn tên)."""
    import json

    parser = Parser(rule)
    mapper = Mapper(rule, year_hint)
    records = list(records)
    if records and all(isinstance(rec, str) for rec in records):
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
            values = value if isinstance(value, list) else [value]
            for value in values:
                if not isinstance(value, dict):
                    raise MappingError(
                        f"JSON record phải là object, không phải "
                        f"{type(value).__name__}")
                decoded.append(value)
        records = decoded
    rows = []
    for n, rec in enumerate(records, 1):
        if not isinstance(rec, dict):
            raise MappingError(
                f"dòng JSONL {n} phải là object JSON, "
                f"không phải {type(rec).__name__}")
        mapper.stats.total += 1
        mapper.stats.parsed += 1
        rows.append(mapper.map_row(parser.parse_record(rec, n)))
    return rows, [], mapper.stats
