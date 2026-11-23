"""Cấu trúc file quy tắc ánh xạ YAML (mục 3B của kế hoạch).

Thêm một nguồn log mới = thêm một file YAML, không sửa dòng Python nào.

Một quyết định thiết kế đáng nói: điều kiện trong `rules` là **đối tượng có cấu
trúc**, không phải chuỗi biểu thức. Tức viết:

    rules:
      - when: {field: invalid, op: not_empty}
        then: unknown_user

chứ không phải `when: "invalid != ''"`.

Hai lý do, và đều là lý do đã dùng cho phiếu truy vấn ở mục 4.1:

  1. AN TOÀN. Quy tắc ánh xạ có thể do AI đề xuất rồi người duyệt. Chuỗi biểu
     thức thì phải `eval()`, tức chạy mã tuỳ ý từ một file mà người dùng cuối
     tải lên. Cấu trúc thì không có gì để chạy.
  2. AI ĐIỀN DỄ HƠN. Mô hình nhỏ điền một JSON có khoá rõ ràng đáng tin cậy hơn
     nhiều so với viết đúng cú pháp một ngôn ngữ biểu thức tự chế.

Đổi lại file dài dòng hơn. Đáng.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import (BaseModel, ConfigDict, Field, field_validator,
                      model_validator)

# ── Các phép biến đổi được phép (mục 3B.2) ────────────────────────────
Op = Literal["eq", "neq", "contains", "startswith", "empty", "not_empty", "in"]
Transform = Literal["lower", "upper", "trim", "strip_domain", "basename", "null_dash",
                    "plus_to_space", "first_public_ip"]
# Tên định dạng giờ có sẵn. Ngoài ra `parse:` nhận một chuỗi strptime bất kỳ
# (có chứa `%`), ví dụ "%Y-%m-%d %H:%M:%S" — xem FieldSpec._check_parse.
TIME_FORMAT_NAMES = ("syslog_bsd", "iso8601", "epoch", "epoch_ms", "apache_clf",
                     "auto")
TimeFormat = str
CastType = Literal["str", "int", "uint16", "uint32", "uint64", "float",
                   "ipv4", "ip", "datetime", "bool"]
SourceFormat = Literal["text", "jsonl", "csv", "tsv", "xml"]


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    op: Op
    value: str | list[str] | None = None

    @model_validator(mode="after")
    def _needs_value(self) -> Condition:
        if self.op in {"empty", "not_empty"}:
            if self.value is not None:
                raise ValueError(f"op '{self.op}' không nhận 'value'")
        elif self.value is None:
            raise ValueError(f"op '{self.op}' bắt buộc phải có 'value'")
        if self.op == "in" and not isinstance(self.value, list):
            raise ValueError("op 'in' cần 'value' là một danh sách")
        return self


# Viết điều kiện dạng ngắn: "result == 'Failed'", "invalid != ''",
# "path contains admin", "code in [401, 403]".
# Tach bang tay chu khong dung mot regex lon: regex voi phep toan dang CHU
# (`contains`, `in`) phai xu ly ranh gioi tu cho dung, va mot bieu thuc tuong
# nhu dung lai lang le khong khop — da vap dung loi do. Vong lap duoi day dai
# hon vai dong nhung doc la hieu, va sai thi thay ngay.
#
# Thu tu QUAN TRONG: phep dai truoc phep ngan.
_PHEP = [("==", "eq"), ("!=", "neq"), ("=~", "contains"),
         (" contains ", "contains"), (" startswith ", "startswith"),
         (" in ", "in")]


def _bo_nhay(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_condition(expr: str) -> dict:
    """Dịch một biểu thức ngắn thành Condition có cấu trúc.

    KHÔNG dùng `eval`. Đây là một bộ phân tích nhỏ chỉ hiểu đúng bảy phép so
    sánh đã khai báo — nên một quy tắc ánh xạ do khách hàng viết không thể
    chạy được mã tuỳ ý, dù họ viết gì vào đó.

    Có mặt vì tài liệu (mục 3B.2) mô tả cú pháp ngắn này, và vì bắt người
    dùng viết `{field: result, op: eq, value: Failed}` cho một điều kiện đơn
    giản là rào cản không cần thiết. Cả hai dạng đều dùng được.
    """
    raw = expr.strip()
    for dau, op in _PHEP:
        i = raw.find(dau)
        if i > 0:
            field, val = raw[:i].strip(), raw[i + len(dau):].strip()
            if not field:
                break
            if op == "in":
                return {"field": field, "op": "in",
                        "value": [_bo_nhay(x) for x in
                                  val.strip("[]").split(",") if x.strip()]}
            val = _bo_nhay(val)
            # `x != ''` nghia la "co gia tri", `x == ''` nghia la "rong".
            # Hai phep nay co op rieng va KHONG nhan `value`.
            if val == "":
                return {"field": field,
                        "op": "not_empty" if op == "neq" else "empty"}
            return {"field": field, "op": op, "value": val}

    raise ValueError(
        f"khong hieu dieu kien {expr!r}. Dang ngan: \"cot == 'gia tri'\", "
        f"\"cot != ''\", \"cot contains x\", \"cot startswith x\", "
        f"\"cot in ['a','b']\". Hoac viet day du: "
        f"{{field: cot, op: eq, value: gia tri}}")


class Rule(BaseModel):
    """Một nhánh if/else. Không có `when` nghĩa là nhánh mặc định."""

    model_config = ConfigDict(extra="forbid")

    when: Condition | None = None
    then: str = ""

    @field_validator("when", mode="before")
    @classmethod
    def _cho_phep_dang_ngan(cls, v):
        return parse_condition(v) if isinstance(v, str) else v

    @model_validator(mode="before")
    @classmethod
    def _cho_phep_else(cls, data):
        """`- else: 'x'` la cach viet khac cua `- then: 'x'` khong co `when`.

        Tai lieu (muc 3B.2) viet dang nay, va no doc tu nhien hon han — mot
        nhanh mac dinh nen trong giong nhanh mac dinh.
        """
        if isinstance(data, dict) and "else" in data:
            data = dict(data)
            data["then"] = data.pop("else") or ""
            data.pop("when", None)
        return data


class FieldSpec(BaseModel):
    """Cách dựng giá trị cho MỘT cột canonical."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    # Nguồn giá trị — chỉ được chọn đúng một trong bốn
    from_: str | None = Field(None, alias="from")
    const: str | None = None
    rules: list[Rule] | None = None
    concat: list[str] | None = None

    # Biến đổi, áp theo thứ tự: lookup -> transform -> parse -> type
    lookup: dict[str, str] | None = None
    default: str | None = None
    transform: list[Transform] = Field(default_factory=list)
    parse: TimeFormat | None = None
    year_hint: Literal["from_filename", "current_year", "none"] = "none"
    # Múi giờ cho giờ KHÔNG kèm múi: "UTC", "+07:00", "Asia/Ho_Chi_Minh".
    # Giờ đã có múi (ISO có Z/+07:00, Apache CLF, strptime có %z) giữ nguyên.
    timezone: str | None = None
    type: CastType = "str"
    # Nguồn dự phòng khi nguồn chính ra rỗng hoặc không đọc/ép được. Lồng
    # nhau được: fallback của fallback. Kiểu ép là của CỘT, không khai lại.
    fallback: FieldSpec | None = None

    @field_validator("parse")
    @classmethod
    def _check_parse(cls, v):
        if v is None or v in TIME_FORMAT_NAMES:
            return v
        if "%" in v:
            import datetime as _dt
            try:   # strptime sai cú pháp thì báo ngay lúc đọc quy tắc
                _dt.datetime(2026, 1, 2, 3, 4, 5).strftime(v)
            except ValueError as e:
                raise ValueError(f"chuỗi strptime không hợp lệ {v!r}: {e}") from None
            return v
        raise ValueError(
            f"định dạng giờ {v!r} không hỗ trợ. Dùng một trong "
            f"{list(TIME_FORMAT_NAMES)} hoặc chuỗi strptime như "
            f"\"%Y-%m-%d %H:%M:%S\"")

    @field_validator("timezone")
    @classmethod
    def _check_tz(cls, v):
        if v is None:
            return v
        from app.data.mapping.timeparse import resolve_tz
        resolve_tz(v)     # ném ValueError nếu không hiểu
        return v

    @field_validator("transform", mode="before")
    @classmethod
    def _transform_chuoi_don(cls, v):
        """`transform: lower` cũng được, không bắt buộc `[lower]`.

        Tài liệu viết dạng ngắn, và đó là dạng người ta gõ theo phản xạ. Bắt
        lỗi ở đây chỉ làm khách hàng bỏ cuộc khi viết quy tắc đầu tiên.
        """
        return [v] if isinstance(v, str) else v

    @model_validator(mode="after")
    def _one_source(self) -> FieldSpec:
        sources = [self.from_, self.const, self.rules, self.concat]
        n = sum(x is not None for x in sources)
        if n != 1:
            raise ValueError(
                "mỗi cột phải có đúng MỘT nguồn giá trị: "
                "'from', 'const', 'rules' hoặc 'concat' "
                f"(đang có {n})"
            )
        if self.lookup is not None and self.from_ is None and self.concat is None:
            raise ValueError("'lookup' chỉ dùng được cùng 'from' hoặc 'concat'")

        # `parse:` chỉ tồn tại để đọc ngày giờ, nên nó LUÔN cho ra datetime.
        #
        # ĐÃ VẤP, và hậu quả nặng: một quy tắc viết `{from: ts, parse: iso8601}`
        # mà quên `type: datetime` thì cột timestamp vẫn là CHUỖI. Khoá phân
        # vùng dựng từ `timestamp.strftime(...)` nên không dựng được, lệnh xoá
        # phân vùng cũ không chạy, và **mỗi lần nạp lại cùng một file là dữ
        # liệu nhân đôi** — không có lỗi nào được báo, chỉ có số sự kiện lớn
        # dần. Tự đặt ở đây thay vì bắt người viết quy tắc nhớ.
        if self.parse is not None and self.type == "str":
            object.__setattr__(self, "type", "datetime")
        return self


class PatternSpec(BaseModel):
    r"""Mot mau regex de boc dong log.

    ## Cai bay `re.VERBOSE`, va cach file nay xu ly

    Bo may bien dich regex voi co `re.VERBOSE` de quy tac viet duoc nhieu
    dong cho de doc. Nhung VERBOSE **bo qua moi dau cach** trong mau — nen
    mot regex viet binh thuong nhu:

        ^(?P<ts>\S+) level=(?P<lv>\w+) user=(?P<u>\S+)

    se khong khop DONG NAO, va bao cao chi noi "boc duoc 0%". Da vap dung
    loi do khi thu nap mot nguon moi: regex thu rieng thi khop, cho vao he
    thong thi 0%.

    Cach xu ly:

      - Regex MOT DONG  -> bien dich khong VERBOSE. Dau cach co nghia dung
        nhu nguoi viet mong doi. Day la truong hop cua khach hang moi.
      - Regex NHIEU DONG -> bien dich VOI VERBOSE (de xuong dong va thut le
        khong tinh). Day la truong hop cua cac quy tac san co.
      - Nhieu dong MA CO dau cach that -> bao loi ngay luc doc quy tac, kem
        huong dan dung `\s` hoac `[ ]`. Bao som con hon de nguoi dung ngoi
        doan tai sao 0%.

    Viet `verbose: true|false` de tu quyet dinh, khong theo suy doan.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    regex: str
    verbose: bool | None = None

    @property
    def dung_verbose(self) -> bool:
        if self.verbose is not None:
            return self.verbose
        return "\n" in self.regex.strip()

    @model_validator(mode="after")
    def _canh_bay_dau_cach(self) -> PatternSpec:
        if not self.dung_verbose:
            return self
        # Bo THUT LE va xuong dong truoc: do chinh la thu VERBOSE sinh ra de
        # bo qua, va co ai cung viet regex nhieu dong co thut le.
        # Chi con lai dau cach NAM GIUA mot dong moi la dau hieu nguoi viet
        # tuong dau cach co nghia.
        tron = "".join(dong.strip() for dong in self.regex.strip().splitlines())
        tron = re.sub(r"\[[^\]]*\]", "", tron)   # bo lop ky tu: [ ] la co y
        tron = re.sub(r"\\.", "", tron)          # bo ky tu thoat: \s, \  ...
        if " " in tron:
            raise ValueError(
                f"mau '{self.name}': regex nhieu dong duoc bien dich o che do "
                f"VERBOSE, nen DAU CACH bi bo qua va mau se khong khop dong "
                f"nao. Dung `\\s` hoac `[ ]` thay cho dau cach, viet regex "
                f"tren MOT dong, hoac them `verbose: false`.")
        return self


class ParseSpec(BaseModel):
    """Bước 1: bóc dòng thô thành các trường."""

    model_config = ConfigDict(extra="forbid")

    format: SourceFormat
    # Nhiều mẫu, thử LẦN LƯỢT cho tới khi khớp. Đây là cách xử lý "cùng loại
    # log nhưng khác định dạng giữa các máy" (mục 2H.4) — ví dụ Apache
    # `combined` trên 2 máy và `common` trên máy cũ.
    patterns: list[PatternSpec] = Field(default_factory=list)
    # Dòng không khớp mẫu nào: giữ lại để soi, chứ đừng vứt im lặng.
    on_no_match: Literal["keep_unparsed", "drop", "error"] = "keep_unparsed"
    # csv/tsv
    has_header: bool = True
    delimiter: str | None = None
    # text: các nhóm regex mà giá trị là chuỗi `khoá=giá trị ...` cần bung thành
    # trường riêng (CEF `ext`, LEEF `attrs`). `kv_sep` rỗng = kiểu CEF (cách
    # nhau bằng dấu cách, giá trị được chứa dấu cách); "\t" = LEEF 1.0;
    # "quoted" = giá trị có dấu cách phải nằm trong ngoặc kép (FortiGate, kv_line).
    kv_fields: list[str] = Field(default_factory=list)
    kv_sep: str | None = None
    # text: gộp log nhiều dòng (stack trace) thành một sự kiện.
    multiline: MultilineSpec | None = None
    # text: dòng mở đầu bằng chuỗi này là CHÚ THÍCH, bỏ qua — không tính là
    # dòng hỏng. IIS W3C ghi "#Software/#Fields:" mỗi lần dịch vụ khởi động lại.
    skip_prefix: str | None = None

    @model_validator(mode="after")
    def _text_needs_patterns(self) -> ParseSpec:
        if self.format == "text" and not self.patterns:
            raise ValueError("format 'text' bắt buộc phải có 'patterns'")
        return self


class KvSpec(BaseModel):
    """Tách chuỗi `khoá=giá trị`.

    `pair_sep` rỗng: các cặp cách nhau bằng khoảng trắng, giá trị được đặt
    trong ngoặc kép để chứa dấu cách (`msg="login failed"` — FortiGate).
    `pair_sep` có giá trị: tách theo nó (Sysmon `Hashes`: `SHA256=..,MD5=..`).
    """

    model_config = ConfigDict(extra="forbid")

    pair_sep: str | None = None
    kv_sep: str = "="


class CsvSpec(BaseModel):
    """Tách MỘT trường theo luật CSV (ngoặc kép, dấu phẩy trong giá trị) và
    đặt tên theo VỊ TRÍ. Tên rỗng hoặc "_" = bỏ cột đó (PAN-OS FUTURE_USE)."""

    model_config = ConfigDict(extra="forbid")

    delimiter: str = ","
    names: list[str] = Field(min_length=1, max_length=300)


class DeriveSpec(BaseModel):
    """Một bước trích trường MỚI từ một trường thô đã có (chạy trước `map`).

    Đúng một trong ba phép:
      regex: nhóm có tên -> trường mới      {from: msg, regex: 'user=(?P<u>\\S+)'}
      kv:    tách cặp khoá=giá trị           {from: Hashes, kv: {pair_sep: ","}}
      json:  giải mã chuỗi JSON + trải phẳng {from: detail, json: true}

    Trường sinh ra mang tiền tố `prefix`, KHÔNG đè trường đã có. Không eval,
    không gọi mạng — vẫn là phép biến đổi tất định.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    regex: str | None = None
    kv: KvSpec | None = None
    json_: bool = Field(False, alias="json")
    # `from` là một TIỀN TỐ: mọi trường `<tiền tố>X` có thêm bản tên `X`.
    # Winlogbeat `winlog.event_data.TargetUserName` = NXLog/XML/EVTX
    # `TargetUserName` -> một mẫu đọc được cả ba.
    unprefix: bool = False
    csv: CsvSpec | None = None
    prefix: str = ""
    # Chỉ chạy bước này khi điều kiện đúng — log CSV theo vị trí có bố cục khác
    # nhau theo loại (PAN-OS TRAFFIC vs THREAT vs SYSTEM).
    when: Condition | None = None

    @field_validator("when", mode="before")
    @classmethod
    def _when_ngan(cls, v):
        return parse_condition(v) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _one_op(self) -> DeriveSpec:
        n = sum([self.regex is not None, self.kv is not None, bool(self.json_),
                 bool(self.unprefix), self.csv is not None])
        if n != 1:
            raise ValueError(
                f"derive từ '{self.from_}': cần đúng MỘT phép 'regex', 'kv', "
                f"'json', 'csv' hoặc 'unprefix' (đang có {n})")
        if self.regex is not None:
            try:
                rx = re.compile(self.regex)
            except re.error as e:
                raise ValueError(f"derive regex không hợp lệ: {e}") from None
            if not rx.groupindex:
                raise ValueError(
                    "derive regex phải có ít nhất một nhóm có tên (?P<ten>...) — "
                    "tên nhóm là tên trường được sinh ra")
        return self


class MultilineSpec(BaseModel):
    """Gộp log nhiều dòng: dòng KHÔNG khớp `start` được nối vào sự kiện trước.

    Ví dụ stack trace Java: `start: '^\\d{4}-\\d{2}-\\d{2}'` — mọi dòng `\\tat ...`
    thuộc về sự kiện có dấu thời gian ngay trên nó.
    """

    model_config = ConfigDict(extra="forbid")

    start: str
    max_lines: int = Field(500, ge=2, le=10_000)

    @field_validator("start")
    @classmethod
    def _compile(cls, v):
        try:
            re.compile(v)
        except re.error as e:
            raise ValueError(f"multiline.start không hợp lệ: {e}") from None
        return v


class ExtraFieldsSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # rest    = mọi trường thô chưa dùng đi vào extra_fields
    # none    = bỏ hết
    # explicit= chỉ những trường liệt kê trong `include`
    mode: Literal["rest", "none", "explicit"] = "rest"
    prefix: str = ""
    include: list[str] = Field(default_factory=list)


class EventIdSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: Literal["hash"] = "hash"
    # CHỈ băm từ NỘI DUNG sự kiện. Tuyệt đối không đưa collector_id vào đây:
    # cùng một dòng log đến qua hai đường (gửi thẳng và qua máy trung gian) sẽ
    # ra hai mã khác nhau và không khử trùng được (mục 2H.5).
    fields: list[str] = Field(min_length=1)


class QualityCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    check: Literal["parse_rate", "not_null", "fill_rate", "enum_closed", "unique"]
    column: str | None = None
    threshold: float | None = None
    values: list[str] | None = None
    severity: Literal["info", "warn", "error"] = "error"


class ObserverSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vendor: str = ""
    product: str = ""
    type: str = ""


class MappingRule(BaseModel):
    """Toàn bộ một file quy tắc ánh xạ."""

    model_config = ConfigDict(extra="forbid")

    id: str
    version: int = 1
    display_name: str = ""
    observer: ObserverSpec = Field(default_factory=ObserverSpec)

    parse: ParseSpec
    # Trích thêm trường từ trường thô, chạy theo thứ tự, trước `map`.
    derive: list[DeriveSpec] = Field(default_factory=list)
    map: dict[str, FieldSpec]
    extra_fields: ExtraFieldsSpec = Field(default_factory=ExtraFieldsSpec)
    event_id: EventIdSpec
    quality: list[QualityCheck] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_targets(self) -> MappingRule:
        """Mọi cột đích phải có thật trong bộ cột chung.

        Đây là phép kiểm bắt lỗi gõ sai tên cột ngay lúc đọc file, thay vì để
        dữ liệu chảy vào rồi mới phát hiện thiếu.
        """
        from app.data.schema import BY_NAME

        unknown = sorted(set(self.map) - set(BY_NAME))
        if unknown:
            raise ValueError(
                f"các cột không có trong bộ cột chung: {unknown}. "
                f"Xem app/data/schema.py"
            )
        if "timestamp" not in self.map:
            raise ValueError("bắt buộc phải ánh xạ cột 'timestamp'")

        missing = sorted(set(self.event_id.fields) - set(self.map))
        if missing:
            raise ValueError(
                f"event_id.fields tham chiếu cột chưa được ánh xạ: {missing}"
            )
        if "collector_id" in self.event_id.fields:
            raise ValueError(
                "event_id KHÔNG được băm collector_id: cùng một dòng log đến "
                "qua hai đường sẽ ra hai mã khác nhau và không khử trùng được "
                "(mục 2H.5)"
            )
        return self


def load(path) -> MappingRule:
    """Đọc và kiểm tra một file quy tắc ánh xạ."""
    import pathlib

    import yaml

    p = pathlib.Path(path)
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    try:
        return MappingRule.model_validate(data)
    except Exception as e:
        raise ValueError(f"{p.name}: {e}") from None
