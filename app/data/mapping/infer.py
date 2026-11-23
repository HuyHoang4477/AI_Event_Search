"""Tự suy ra cách bóc một log TEXT chưa có mẫu nào khớp (B10).

Trước đây: log text không khớp thư viện mẫu (syslog, Apache, CEF…) thì bước dò
trả về RỖNG và người dùng phải tự viết regex — rào cản lớn nhất còn lại của
việc "nạp được mọi loại log".

Cách làm — TẤT ĐỊNH, không gọi AI:

  1. Tách mỗi dòng thành token và nhận dạng loại: giờ (ISO, syslog, Apache,
     log4j…), mức log (INFO/ERROR…), [ngoặc vuông], "chuỗi", IP, số,
     `chương_trình[pid]:`, k=v, từ.
  2. Log nhiều dòng: nếu phần lớn dòng mở đầu bằng giờ mà một số dòng thì
     không (stack trace) -> `multiline.start` = mẫu giờ đó.
  3. Tìm PHẦN ĐẦU DÒNG có cấu trúc giống nhau ở ≥ 90% sự kiện; phần còn lại
     là `msg`. Vị trí có giá trị không đổi (như "-") thành chữ cố định.
  4. Sinh regex có nhóm tên, chạy lại trên mẫu để đo tỉ lệ khớp.

AI (tuỳ chọn, routes_mapping `/infer-pattern`) chỉ được ĐẶT LẠI TÊN / chỉnh
regex này, và kết quả của AI phải qua kiểm chứng trên chính dữ liệu mẫu.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# (loại, regex nhận dạng token tại vị trí hiện tại). Thứ tự QUAN TRỌNG:
# giờ có dấu cách ("2026-11-21 09:00:00,001") phải được thử trước "từ".
_TS_ISO = r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
_TS_SLASH = r"\d{4}/\d{2}/\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?"
_TS_SYSLOG = r"[A-Z][a-z]{2}\s+\d{1,2}(?:\s+\d{4})?\s+\d{2}:\d{2}:\d{2}"
_TS_CLF = r"\[\d{2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2}\s[+-]\d{4}\]"
_TS_EPOCH = r"\d{10}(?:\.\d{1,9})?(?=\s|$)"
_LEVEL = (r"(?:TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|ERR|CRIT|CRITICAL|FATAL|"
          r"ALERT|EMERG|SEVERE|Trace|Debug|Info|Notice|Warn|Warning|Error|Fatal)(?=\s|$|:)")
_IPV4 = r"\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?(?=\s|$|,)"
_IPV6 = r"(?=[0-9a-fA-F:]*::?[0-9a-fA-F])[0-9a-fA-F]{0,4}(?::[0-9a-fA-F]{0,4}){2,7}(?=\s|$)"

TOKEN_TYPES: list[tuple[str, str]] = [
    ("ts", _TS_ISO), ("ts", _TS_SLASH), ("ts", _TS_SYSLOG), ("ts_clf", _TS_CLF),
    ("ts", _TS_EPOCH),
    ("level", _LEVEL),
    ("bracket", r"\[[^\]]*\]"),
    ("quoted", r'"(?:[^"\\]|\\.)*"'),
    ("ip", _IPV4), ("ip", _IPV6),
    ("tag", r"[A-Za-z][\w\-/.]*(?:\[\d+\])?:(?=\s|$)"),
    ("kv", r"[A-Za-z_][\w.\-]*=\S*"),
    ("int", r"-?\d+(?=\s|$)"),
    ("word", r"\S+"),
]
_COMPILED = [(k, re.compile(rx)) for k, rx in TOKEN_TYPES]

# Regex CÓ NHÓM cho từng loại (tên nhóm điền sau).
_CAPTURE = {
    "ts": None,                              # dùng nguyên mẫu giờ đã khớp
    "ts_clf": None,
    "level": r"(?P<{n}>[A-Za-z]+)",
    "bracket": r"\[(?P<{n}>[^\]]*)\]",
    "quoted": r'"(?P<{n}>(?:[^"\\]|\\.)*)"',
    "ip": r"(?P<{n}>[0-9a-fA-F.:]+)",
    "tag": r"(?P<{n}>[A-Za-z][\w\-/.]*)(?:\[(?P<{n}_pid>\d+)\])?:",
    "int": r"(?P<{n}>-?\d+)",
    "word": r"(?P<{n}>\S+)",
}

MAX_HEADER = 10


@dataclass
class Token:
    kind: str
    text: str
    ts_rx: str = ""          # với giờ: mẫu đã khớp (để dựng lại regex)


@dataclass
class Inferred:
    regex: str
    match_rate: float
    multiline_start: str | None = None
    time_format: str | None = None
    derive_kv_from: str | None = None
    events: int = 0
    explanation: list[str] = field(default_factory=list)


def tokenize(line: str, limit: int = MAX_HEADER + 2) -> list[Token]:
    out: list[Token] = []
    pos = 0
    n = len(line)
    while pos < n and len(out) < limit:
        while pos < n and line[pos].isspace():
            pos += 1
        if pos >= n:
            break
        for kind, rx in _COMPILED:
            m = rx.match(line, pos)
            if m and m.end() > pos:
                ts_rx = ""
                if kind in ("ts", "ts_clf"):
                    ts_rx = next(r for k, r in TOKEN_TYPES
                                 if k == kind and re.fullmatch(r, m.group(0)))
                out.append(Token(kind, m.group(0), ts_rx))
                pos = m.end()
                break
    return out


def _start_pattern(lines: list[str]) -> tuple[str | None, list[str]]:
    """Phát hiện log nhiều dòng. Trả (regex mở đầu sự kiện | None, các sự kiện)."""
    firsts = [tokenize(x, 1) for x in lines]
    kinds = Counter((t[0].kind, t[0].ts_rx) for t in firsts if t and t[0].kind in ("ts", "ts_clf"))
    if not kinds:
        return None, lines
    (kind, ts_rx), n = kinds.most_common(1)[0]
    share = n / len(lines)
    # Đa số dòng mở đầu bằng giờ nhưng không phải tất cả -> các dòng còn lại
    # là phần nối (stack trace, thông điệp nhiều dòng).
    if share >= 0.995 or share < 0.2:
        return None, lines
    start = "^" + ts_rx
    rx = re.compile(start)
    events: list[str] = []
    for ln in lines:
        if rx.search(ln) or not events:
            events.append(ln)
        else:
            events[-1] += "\n" + ln
    return start, events


def _name_fields(kinds: list[str], values: list[list[str]]) -> list[str]:
    """Đặt tên nhóm theo loại + vị trí. AI có thể đặt lại tên có nghĩa hơn."""
    names: list[str] = []
    used: Counter = Counter()

    def take(base: str) -> str:
        used[base] += 1
        return base if used[base] == 1 else f"{base}{used[base]}"

    for i, k in enumerate(kinds):
        if k in ("ts", "ts_clf"):
            names.append(take("ts"))
        elif k == "level":
            names.append(take("level"))
        elif k == "bracket":
            vals = [v[i].strip("[]") for v in values]
            if all(x.isdigit() for x in vals if x):
                names.append(take("pid"))
            elif all(re.fullmatch(_LEVEL.split("(?=")[0], x, re.IGNORECASE) for x in vals if x):
                names.append(take("level"))         # nginx: [error], [warn]
            else:
                names.append(take("thread"))
        elif k == "tag":
            names.append(take("program"))
        elif k == "ip":
            names.append(take("src_ip" if "src_ip" not in used else "dst_ip"))
        elif k == "word":
            vals = [v[i] for v in values]
            prev = kinds[i - 1] if i else ""
            if all(re.fullmatch(r"[a-zA-Z_][\w$]*(?:\.[\w$]+)+", x) for x in vals):
                names.append(take("logger"))
            elif prev in ("ts", "ts_clf") and i + 1 < len(kinds) and kinds[i + 1] == "tag":
                names.append(take("host"))
            else:
                names.append(take(f"field{i + 1}"))
        else:
            names.append(take(f"field{i + 1}"))
    return names


def infer(lines: list[str]) -> Inferred | None:
    lines = [x.rstrip("\r\n") for x in lines if x.strip()][:500]
    if len(lines) < 2:
        return None
    start, events = _start_pattern(lines)
    heads = [e.split("\n", 1)[0] for e in events]
    toks = [tokenize(h) for h in heads]
    total = len(toks)

    # Phần đầu dòng: vị trí i được nhận nếu ≥ 90% sự kiện có CÙNG loại token.
    kinds: list[str] = []
    consts: list[str | None] = []
    ts_rx: list[str] = []
    for i in range(MAX_HEADER):
        col = [t[i] for t in toks if len(t) > i]
        if len(col) < 0.9 * total:
            break
        kc = Counter((c.kind, c.ts_rx) for c in col)
        (kind, rx), n = kc.most_common(1)[0]
        if n < 0.9 * total or kind == "kv":
            break                              # từ đây là thông điệp tự do / k=v
        texts = Counter(c.text for c in col)
        const = None
        if len(texts) == 1:
            only = next(iter(texts))
            # Chỉ DẤU PHÂN CÁCH ("-", ":", "|") mới là chữ cố định. Một từ
            # giống nhau trong vài dòng mẫu (tên logger, "login") vẫn là TRƯỜNG
            # — coi nó cố định là học thuộc mẫu, dòng thật khác chữ sẽ không khớp.
            if not re.search(r"\w", only) or total >= 200:
                const = only
        if kind == "word" and const is None:
            # Từ thay đổi: chỉ nhận khi theo sau là vị trí có cấu trúc (chữ cố
            # định như "-", hoặc chương_trình:) — không thì đó là câu văn.
            nxt = [t[i + 1] for t in toks if len(t) > i + 1]
            nk = Counter(c.kind for c in nxt).most_common(1)
            nt = Counter(c.text for c in nxt)
            sep = len(nt) == 1 and not re.search(r"\w", next(iter(nt)))
            structured_next = nk and nk[0][1] >= 0.9 * total and (
                nk[0][0] in ("tag", "level", "bracket", "ip", "ts") or sep)
            if not structured_next:
                break
        kinds.append(kind)
        consts.append(const)
        ts_rx.append(rx)

    if not kinds or not any(k in ("ts", "ts_clf") for k in kinds):
        return None                            # không có giờ thì chưa đủ để nạp
    values = [[t[i].text for i in range(len(kinds))] for t in toks if len(t) >= len(kinds)]
    names = _name_fields(kinds, values)

    parts: list[str] = []
    for k, c, rx, name in zip(kinds, consts, ts_rx, names):
        if k in ("ts", "ts_clf"):
            inner = rx[2:-2] if k == "ts_clf" else rx      # bỏ \[ \] của CLF
            parts.append(rf"\[(?P<{name}>{inner})\]" if k == "ts_clf" else f"(?P<{name}>{inner})")
        elif c is not None and k in ("word", "int", "level"):
            parts.append(re.escape(c))
        else:
            parts.append(_CAPTURE[k].format(n=name))
    regex = "^" + r"\s+".join(parts) + r"(?:\s+(?P<msg>.*))?$"

    flags = re.DOTALL if start else 0
    crx = re.compile(regex, flags)
    matched = [m for m in (crx.match(e) for e in events) if m]
    rate = len(matched) / len(events)

    from app.data.mapping.engine import split_kv
    from app.data.mapping.timeparse import guess_format

    ts_name = names[kinds.index("ts") if "ts" in kinds else kinds.index("ts_clf")]
    tf = guess_format([m.group(ts_name) for m in matched[:30]])
    msgs = [m.group("msg") or "" for m in matched]
    kv_share = sum(1 for x in msgs if len(split_kv(x)) >= 1) / max(len(msgs), 1)

    expl = [f"{len(events)} sự kiện" + (f" (gộp từ {len(lines)} dòng — log nhiều dòng)" if start else ""),
            "phần đầu dòng: " + ", ".join(
                f"{n}={k}" if c is None else f"'{c}'" for n, k, c in zip(names, kinds, consts)),
            f"định dạng giờ: {tf}", f"khớp {rate:.0%}"]
    return Inferred(regex=regex, match_rate=rate, multiline_start=start, time_format=tf,
                    derive_kv_from="msg" if kv_share >= 0.3 else None,
                    events=len(events), explanation=expl)


def events_of(lines: list[str], multiline_start: str | None) -> list[str]:
    lines = [x.rstrip("\r\n") for x in lines if x.strip()][:500]
    if not multiline_start:
        return lines
    rx = re.compile(multiline_start)
    events: list[str] = []
    for ln in lines:
        if rx.search(ln) or not events:
            events.append(ln)
        else:
            events[-1] += "\n" + ln
    return events


def records(inf: Inferred, lines: list[str]) -> list[dict[str, str]]:
    """Áp kết quả suy luận lên mẫu -> bản ghi (cho bước dò hiển thị trường)."""
    from app.data.mapping.engine import split_kv

    events = events_of(lines, inf.multiline_start)
    crx = re.compile(inf.regex, re.DOTALL if inf.multiline_start else 0)
    out = []
    for e in events:
        m = crx.match(e)
        if not m:
            continue
        r = {k: (v or "") for k, v in m.groupdict().items()}
        if inf.derive_kv_from:
            for k, v in split_kv(r.get("msg", "")).items():
                r.setdefault(k, v)
        out.append(r)
    return out
