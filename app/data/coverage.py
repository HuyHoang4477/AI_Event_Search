"""Đo độ ĐÚNG ECS của mẫu ánh xạ — so với đầu ra của chính Elastic (B9).

Bộ test của elastic/integrations đi theo cặp:
    test-xxx.log             log thô
    test-xxx.log-expected.json   {"expected": [<tài liệu ECS>, ...]} cùng thứ tự

Tài liệu ECS đó do pipeline của Elastic sinh ra — thứ gần nhất với "đáp án ECS"
mà một dự án ngoài Elastic có được. Ta chạy mẫu của mình trên TỪNG bản ghi, đổi
kết quả sang tên ECS (app/data/ecs.py) rồi so từng trường.

Bốn con số (M1–M4 trong docs/ingestion_module.md):

  M1 bóc tách   % bản ghi mẫu của ta nạp được
  M2 độ phủ     trong các trường Elastic CÓ giá trị, % trường ta cũng có giá trị
  M3 độ đúng    trong các trường CẢ HAI có giá trị, % giá trị khớp
  M4 thêm       trường ta có mà Elastic không có (có thể là cải thiện, có thể là nhiễu)

Chỉ so các trường có giá trị CHUẨN HOÁ được. Không so:
  event.action, event.code (mỗi hãng / mỗi mẫu đặt tên riêng, ECS không quy định),
  message, event.id, labels, event.dataset, related.*, event.ingested...
"""

from __future__ import annotations

from app.data.mapping.engine import split_lines
import datetime as dt
import ipaddress
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.data import ecs

# Trường ECS đem ra so. Giá trị chuẩn hoá, có nghĩa giống nhau ở mọi hệ thống.
COMPARED = (
    "@timestamp", "event.kind", "event.category", "event.outcome",
    "observer.vendor", "observer.product", "observer.type", "observer.hostname",
    "source.ip", "source.port", "source.bytes", "source.packets",
    "destination.ip", "destination.port", "destination.bytes", "destination.packets",
    "network.transport", "network.protocol", "network.direction",
    "host.name", "user.name", "user.domain",
    "process.name", "process.pid", "process.command_line",
    "process.parent.name", "process.parent.pid",
    "file.path", "file.hash.sha256",
    "http.request.method", "http.response.status_code",
    "url.domain", "user_agent.original", "rule.name",
    # B12
    "user.target.name", "dns.question.name", "tls.client.server_name",
    "registry.path", "cloud.account.id", "cloud.region",
)

_CI = {"user.name", "user.domain", "host.name", "observer.hostname", "observer.vendor",
       "observer.product", "network.protocol", "http.request.method", "process.name",
       "process.parent.name", "file.hash.sha256", "url.domain", "network.transport",
       "file.path", "user.target.name", "dns.question.name",
       "tls.client.server_name", "registry.path"}


def _flatten(d: dict, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out


def ours_to_ecs(row: dict[str, Any]) -> dict[str, Any]:
    """Một dòng của bảng chung -> {tên ECS: giá trị} (chỉ trường 1-1 với cột).

    Phải cho ra ĐÚNG giá trị mà view soc.ecs_events cho ra — các phép đổi giá
    trị ở view (event.kind flow -> event) được lặp lại ở đây.
    """
    out: dict[str, Any] = {}
    if row.get("event_kind"):
        out["event.kind"] = "event" if row["event_kind"] == "flow" else row["event_kind"]
    for f in ecs.FIELDS:
        if f.kind == "derived" or len(f.columns) != 1:
            continue
        v = row.get(f.columns[0])
        if v in (None, "", {}):
            continue
        out[f.name] = v
    return out


def _norm(name: str, v: Any) -> Any:
    if v is None:
        return None
    if name == "@timestamp":
        if isinstance(v, dt.datetime):
            t = v
        else:
            try:
                t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            except ValueError:
                return str(v)
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        return t.astimezone(dt.timezone.utc).replace(microsecond=0)
    if name.endswith(".ip"):
        try:
            ip = ipaddress.ip_address(str(v).strip("[]"))
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            return str(ip)
        except ValueError:
            return str(v)
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s.lower() if name in _CI else s


def _equal(name: str, ours: Any, theirs: Any) -> bool:
    a = _norm(name, ours)
    # ECS cho phép mảng (event.category: ["network", "intrusion_detection"]).
    cands = theirs if isinstance(theirs, list) else [theirs]
    if name == "@timestamp" and isinstance(ours, dt.datetime) and isinstance(theirs, str):
        # Log không ghi múi giờ (PAN-OS, ASA): Elastic gắn múi của môi trường
        # test, mẫu của ta gắn `timezone:` (mặc định UTC, có chú thích [ĐỔI]).
        # Cùng GIỜ ĐỒNG HỒ = cùng cách đọc, khác giả định cấu hình -> tính đúng.
        try:
            local = dt.datetime.fromisoformat(theirs.replace("Z", "+00:00"))
            if local.utcoffset() and local.replace(tzinfo=None, microsecond=0) == \
                    ours.astimezone(dt.timezone.utc).replace(tzinfo=None, microsecond=0):
                return True
        except ValueError:
            pass
    for b in cands:
        b = _norm(name, b)
        if a == b:
            return True
        if name == "@timestamp" and isinstance(a, dt.datetime) and isinstance(b, dt.datetime):
            if abs((a - b).total_seconds()) <= 1:
                return True
        # Tên file / tiến trình: Elastic đôi khi giữ đường dẫn đầy đủ.
        if name in {"process.name", "process.parent.name"} and isinstance(b, str):
            if b.replace("\\", "/").rsplit("/", 1)[-1] == a:
                return True
    return False


@dataclass
class FieldStat:
    expected: int = 0      # Elastic có giá trị
    filled: int = 0        # ta cũng có giá trị
    correct: int = 0       # và khớp
    extra: int = 0         # ta có, Elastic không
    wrong_samples: list = field(default_factory=list)


@dataclass
class Report:
    template: str
    records: int = 0
    parsed: int = 0
    fields: dict[str, FieldStat] = field(default_factory=lambda: defaultdict(FieldStat))
    skipped_files: list[str] = field(default_factory=list)

    @property
    def m1(self) -> float:
        return self.parsed / self.records if self.records else 0.0

    def _tot(self, attr: str) -> int:
        return sum(getattr(s, attr) for s in self.fields.values())

    @property
    def m2(self) -> float:
        e = self._tot("expected")
        return self._tot("filled") / e if e else 0.0

    @property
    def m3(self) -> float:
        f = self._tot("filled")
        return self._tot("correct") / f if f else 0.0

    @property
    def m4(self) -> int:
        return self._tot("extra")


def compare_pair(rule, records: list[str], expected: list[dict], report: Report) -> None:
    """So từng bản ghi (cùng thứ tự). `records`: mỗi phần tử là MỘT bản ghi thô."""
    from app.data import pipeline

    for raw, exp in zip(records, expected):
        report.records += 1
        rows, _, _ = pipeline.map_rows(rule, split_lines(raw) or [raw], "eval")
        if not rows:
            continue
        report.parsed += 1
        ours = ours_to_ecs(rows[0])
        theirs = _flatten(exp)
        for name in COMPARED:
            t = theirs.get(name)
            t_has = t not in (None, "", [])
            o = ours.get(name)
            st = report.fields[name]
            if t_has:
                st.expected += 1
                if o is not None:
                    st.filled += 1
                    if _equal(name, o, t):
                        st.correct += 1
                    elif len(st.wrong_samples) < 3:
                        st.wrong_samples.append((str(o)[:60], str(t)[:60]))
            elif o is not None:
                st.extra += 1


def split_records(text: str, kind: str) -> list[str]:
    """Đầu vào test -> danh sách bản ghi thô, đúng thứ tự Elastic dùng."""
    if kind == "events":                       # {"events": [...]}
        data = json.loads(text)
        return [json.dumps(e, ensure_ascii=False) for e in data.get("events", [])]
    return [ln for ln in split_lines(text) if ln.strip()]


def align(records: list[str], expected: list[dict]) -> list[tuple[str, dict]]:
    """Ghép bản ghi thô với đáp án.

    Cùng số lượng -> theo thứ tự. Lệch (pipeline Elastic bỏ dòng, hoặc gộp)
    -> ghép theo `event.original` (bộ test bật preserve_original_event). Không
    ghép được thì trả rỗng — không đoán.
    """
    if len(records) == len(expected):
        return list(zip(records, expected))
    by_orig: dict[str, dict] = {}
    for e in expected:
        o = (e.get("event") or {}).get("original")
        if isinstance(o, str):
            by_orig.setdefault(o.strip(), e)
    if not by_orig:
        return []
    return [(r, by_orig[r.strip()]) for r in records if r.strip() in by_orig]


def load_expected(text: str) -> list[dict]:
    return json.loads(text).get("expected", [])


def format_report(r: Report) -> str:
    lines = [f"══ {r.template}: {r.records} bản ghi · M1 bóc {r.m1:.1%} · "
             f"M2 phủ {r.m2:.1%} · M3 đúng {r.m3:.1%} · M4 thêm {r.m4}"]
    for name in COMPARED:
        s = r.fields.get(name)
        if not s or (s.expected == 0 and s.extra == 0):
            continue
        cov = s.filled / s.expected if s.expected else 0
        acc = s.correct / s.filled if s.filled else 0
        bad = f"  sai vd {s.wrong_samples[:2]}" if s.filled and acc < 1 else ""
        lines.append(f"   {name:28} Elastic {s.expected:4}  phủ {cov:6.1%}  "
                     f"đúng {acc:6.1%}  thêm {s.extra:3}{bad}")
    if r.skipped_files:
        lines.append(f"   bỏ qua (số bản ghi lệch): {r.skipped_files}")
    return "\n".join(lines)


def summary(reports: list[Report]) -> str:
    c = Counter()
    for r in reports:
        c["e"] += r._tot("expected")
        c["f"] += r._tot("filled")
        c["c"] += r._tot("correct")
        c["n"] += r.records
        c["p"] += r.parsed
    m2 = c["f"] / c["e"] if c["e"] else 0
    m3 = c["c"] / c["f"] if c["f"] else 0
    return (f"TỔNG {len(reports)} mẫu · {c['n']} bản ghi · M1 {c['p'] / max(c['n'], 1):.1%}"
            f" · M2 phủ {m2:.1%} · M3 đúng {m3:.1%}")
