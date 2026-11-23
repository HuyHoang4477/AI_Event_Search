"""Đọc thời gian trong log — một chỗ duy nhất cho bộ máy nạp VÀ bước dò.

Mỗi hãng ghi giờ một kiểu; đây là nơi duy nhất biết các kiểu đó. Bước dò
(detect.py) dùng `guess_format` để đề xuất, bộ máy (engine.py) dùng
`parse_time` để đọc — cùng một danh sách, nên định dạng được đề xuất chắc chắn
đọc được lúc nạp.

Ba quy ước:

  1. Kết quả LUÔN là datetime có múi giờ UTC, hoặc None. Không bao giờ bịa giờ.
  2. Giờ không kèm múi được hiểu theo `tz` (mặc định UTC). Giờ đã có múi giữ
     nguyên rồi quy về UTC — `tz` không đè lên nó.
  3. Định dạng không có năm (syslog BSD, strptime thiếu %Y) lấy năm từ ngoài;
     nếu ra thời điểm ở TƯƠNG LAI quá 1 ngày thì lùi một năm (log tháng 12 nạp
     vào tháng 1).
"""

from __future__ import annotations

import datetime as dt
import re
from functools import lru_cache

UTC = dt.timezone.utc

_SYSLOG_BSD = "%b %d %H:%M:%S"
_APACHE_CLF = "%d/%b/%Y:%H:%M:%S %z"

# Danh sách cho `parse: auto`, thử theo THỨ TỰ CỐ ĐỊNH (tất định).
#
# Cố ý KHÔNG có dạng ngày/tháng gạch chéo 24 giờ (`01/02/2026 10:00:00`): nó vừa
# là 1 tháng 2 (VN, châu Âu) vừa là 2 tháng 1 (Mỹ), và đoán sai thì không ai
# phát hiện. Gặp dạng đó phải khai strptime rõ ràng. Dạng có AM/PM thì gần như
# chắc chắn là kiểu Mỹ (IIS, xuất từ Excel/Event Viewer bản tiếng Anh).
AUTO_STRPTIME: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M:%S.%f",
    "%b %d %Y %H:%M:%S",            # Cisco ASA: Nov 21 2026 10:00:00
    "%b %d %Y %H:%M:%S.%f",
    "%d-%b-%Y %H:%M:%S",            # 21-Nov-2026 10:00:00
    "%d-%b-%Y %H:%M:%S.%f",         # BIND: 21-Nov-2026 10:00:00.123
    "%a %b %d %H:%M:%S %Y",         # ctime: Sat Nov 21 10:00:00 2026
    "%m/%d/%Y %I:%M:%S %p",         # 11/21/2026 3:04:05 PM
    "%Y%m%d%H%M%S",
    "%Y%m%dT%H%M%S",
)


@lru_cache(maxsize=64)
def resolve_tz(name: str | None) -> dt.tzinfo:
    """'UTC' | '+07:00' | '+0700' | 'Asia/Ho_Chi_Minh' -> tzinfo. Sai thì ValueError."""
    if not name or name.strip().upper() in {"UTC", "Z", "GMT"}:
        return UTC
    s = name.strip()
    m = re.fullmatch(r"([+-])(\d{1,2}):?(\d{2})?", s)
    if m:
        h, mm = int(m.group(2)), int(m.group(3) or 0)
        if h > 14 or mm > 59:
            raise ValueError(f"độ lệch múi giờ không hợp lệ: {name!r}")
        off = dt.timedelta(hours=h, minutes=mm)
        return dt.timezone(off if m.group(1) == "+" else -off)
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(s)
    except Exception:
        raise ValueError(
            f"không hiểu múi giờ {name!r}. Dùng 'UTC', '+07:00' hoặc tên IANA "
            f"như 'Asia/Ho_Chi_Minh'") from None


def _finish(t: dt.datetime, tz: dt.tzinfo) -> dt.datetime:
    if t.tzinfo is None:
        t = t.replace(tzinfo=tz)
    return t.astimezone(UTC)


def _roll_year(t: dt.datetime, year: int) -> dt.datetime:
    """Gán năm cho giờ không có năm; ra tương lai quá 1 ngày thì lùi một năm."""
    try:
        t = t.replace(year=year)
    except ValueError:          # 29/2 ở năm không nhuận
        t = t.replace(year=year, day=28)
    now = dt.datetime.now(UTC)
    probe = t if t.tzinfo else t.replace(tzinfo=UTC)
    if probe - now > dt.timedelta(days=1):
        try:
            t = t.replace(year=year - 1)
        except ValueError:
            t = t.replace(year=year - 1, day=28)
    return t


# Số chữ số của phần nguyên -> đơn vị. FortiGate `eventtime` là NANO giây
# (19 chữ số) ở bản mới, giây ở bản cũ — cùng một trường, hai đơn vị.
_EPOCH_SCALE = {10: 1, 13: 1_000, 16: 1_000_000, 19: 1_000_000_000}


def _epoch(v: str) -> dt.datetime:
    whole = v.split(".", 1)[0].lstrip("-")
    scale = _EPOCH_SCALE.get(len(whole), 1)
    if scale == 1:
        return dt.datetime.fromtimestamp(float(v), UTC)
    # Chia nguyên để không mất độ chính xác của số 19 chữ số khi qua float.
    sec, frac = divmod(int(whole), scale)
    return (dt.datetime.fromtimestamp(sec, UTC)
            + dt.timedelta(microseconds=frac * 1_000_000 // scale))


def _iso(v: str) -> dt.datetime:
    # log4j/Python logging viết phần lẻ giây bằng dấu phẩy: 10:00:00,123
    v = re.sub(r"(\d{2}:\d{2}:\d{2}),(\d+)", r"\1.\2", v)
    return dt.datetime.fromisoformat(v.replace("Z", "+00:00"))


def _strptime(v: str, fmt: str, year: int) -> dt.datetime:
    t = dt.datetime.strptime(v, fmt)
    if "%Y" not in fmt and "%y" not in fmt:
        t = _roll_year(t, year)
    return t


def _named(v: str, fmt: str, year: int) -> dt.datetime | None:
    if fmt == "syslog_bsd":
        # Agent đã chuẩn hoá sang ISO 8601 -> dùng thẳng.
        if len(v) >= 19 and v[:4].isdigit() and v[4] == "-":
            return _iso(v)
        return _roll_year(dt.datetime.strptime(" ".join(v.split()), _SYSLOG_BSD), year)
    if fmt == "iso8601":
        return _iso(v)
    if fmt == "epoch":     # nhận cả phần thập phân (Zeek: 1709780712.123456)
        return _epoch(v)
    if fmt == "epoch_ms":
        return dt.datetime.fromtimestamp(float(v) / 1000, UTC)
    if fmt == "apache_clf":
        return dt.datetime.strptime(v, _APACHE_CLF)
    if fmt == "auto":
        return _auto(v, year)
    return _strptime(v, fmt, year)


def _auto(v: str, year: int) -> dt.datetime | None:
    if re.fullmatch(r"\d{10}(\d{3}|\d{6}|\d{9})?(\.\d+)?", v):
        return _epoch(v)
    for name in ("iso8601", "apache_clf", "syslog_bsd"):
        try:
            return _named(v, name, year)
        except (ValueError, OverflowError):
            pass
    for f in AUTO_STRPTIME:
        try:
            return _strptime(v, f, year)
        except ValueError:
            pass
    return None


def parse_time(value: str, fmt: str | None, year: int,
               tz: str | None = None) -> dt.datetime | None:
    """Đọc một giá trị giờ. Hỏng thì None — không bịa."""
    v = (value or "").strip()
    if not v or v == "-":
        return None
    try:
        t = _named(v, fmt or "iso8601", year)
    except (ValueError, OverflowError, OSError):
        return None
    return _finish(t, resolve_tz(tz)) if t is not None else None


def guess_format(samples: list[str]) -> str:
    """Đề xuất `parse:` cho bước dò: tên có sẵn hoặc chuỗi strptime.

    Chọn định dạng đọc được MỌI mẫu. Không có thì trả `auto` để người dùng
    thấy ngay ở bước chạy thử nếu vẫn hỏng.
    """
    vals = [s.strip() for s in samples if s and s.strip() not in ("", "-")]
    if not vals:
        return "iso8601"
    year = dt.datetime.now(UTC).year

    def all_ok(fmt: str) -> bool:
        for s in vals:
            try:
                if _named(s, fmt, year) is None:
                    return False
            except (ValueError, OverflowError, OSError):
                return False
        return True

    if all(re.fullmatch(r"\d{13}(\.\d+)?", s) for s in vals):
        return "epoch_ms"
    if all(re.fullmatch(r"\d{10}(\d{6}|\d{9})?(\.\d+)?", s) for s in vals):
        return "epoch"      # tự nhận giây / micro / nano theo số chữ số
    for name in ("syslog_bsd", "apache_clf"):
        # syslog_bsd chấp nhận cả ISO (agent chuẩn hoá) — chỉ chọn khi mẫu
        # thật sự là "Mar  7 03:12:41".
        if name == "syslog_bsd" and not all(re.match(r"[A-Za-z]{3}\s", s) for s in vals):
            continue
        if all_ok(name):
            return name
    if all_ok("iso8601"):
        return "iso8601"
    for f in AUTO_STRPTIME:
        if all_ok(f):
            return f
    return "auto"
