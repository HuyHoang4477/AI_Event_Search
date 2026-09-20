"""Phiếu truy vấn JSON — hợp đồng giữa AI và cơ sở dữ liệu (mục 4 của kế hoạch).

AI không viết SQL. AI điền một phiếu có cấu trúc, rồi MÁY dịch phiếu ra SQL.

Bốn lý do, viết được thẳng vào báo cáo:

  1. AN TOÀN TỪ GỐC. Phiếu này có `table` chỉ nhận đúng một giá trị và bắt buộc
     ít nhất một phép đếm. Nó KHÔNG THỂ diễn đạt `DROP TABLE` hay lệnh lấy dòng
     thô — lệnh nguy hiểm không nằm trong ngôn ngữ mà AI được phép nói. Còn nếu
     để AI viết SQL tự do thì phải đi bắt lỗi SAU khi nó đã sinh ra.

  2. BÁO LỖI CHO MÁY SỬA ĐƯỢC. Sai phiếu thì nhận được
     `metrics.0.field: 'src_ip' không phải cột hợp lệ` — đưa thẳng lại cho AI.
     Lỗi cú pháp SQL (`Syntax error at position 147`) thì AI khó đoán sửa gì.

  3. ĐƯỢC LUÔN CẤU HÌNH BIỂU ĐỒ. Hỏi AI SQL rồi đoán biểu đồ từ kết quả là cách
     làm dễ vỡ. Hỏi luôn `chart` trong cùng phiếu thì nó thành ý định khai báo
     rõ ràng, kiểm tra chéo được với các cột đã sinh.

  4. MÔ HÌNH NHỎ LÀM ĐƯỢC. Qwen2.5-3B viết SQL ClickHouse đúng là tung đồng xu.
     Điền một JSON 10 ô thì nó làm tốt. Tuyên bố "chạy được model 3B" phụ thuộc
     hoàn toàn vào thiết kế này.

Cái giá: phiếu không diễn đạt được self-join, window function, CTE. Với câu hỏi
thống kê của SOC — 90% nhu cầu thật và 100% ba kịch bản — thì đủ.

CHÚ Ý CÁI KHÔNG CÓ: không có ô `select_fields`, không có `intent="search"`.
Phiếu này về mặt cấu trúc không có cách nào trả về một dòng log. Đó là toàn bộ
cơ chế chống rò rỉ dữ liệu, và kiểm chứng được bằng cách đọc 40 dòng ở dưới.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ── Từ vựng cho phép ──────────────────────────────────────────────────
Agg = Literal["count", "count_distinct", "sum", "avg", "min", "max",
              "p95", "count_if", "rate_per_sec"]
Op = Literal["eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in",
             "contains", "starts_with", "between", "is_empty", "is_not_empty",
             "cidr"]
Bucket = Literal["1m", "5m", "15m", "1h", "6h", "1d"]
Intent = Literal["aggregate", "timeseries", "topn", "distribution"]
ChartType = Literal["bar", "line", "area", "pie", "table", "scatter"]

# Bảng và view mà phiếu được phép nhắc tới. Danh sách đóng, không mở rộng
# lúc chạy: bảng đáp án `eval_ground_truth` và bảng bản ghi gốc `event_raw`
# cố tình vắng mặt.
Table = Literal["soc_unified_events", "v_scan_1m", "v_auth_1m", "v_session_1m",
                "v_auth_events", "v_network_events", "v_process_events"]

ALIAS_RE = r"^[a-z][a-z0-9_]{0,30}$"
RELATIVE_RE = r"^\d{1,4}[mhdw]$"


class TimeRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["relative", "absolute", "all"]
    last: str | None = Field(None, pattern=RELATIVE_RE)   # "24h", "7d", "30m"
    start: dt.datetime | None = None
    end: dt.datetime | None = None

    @model_validator(mode="after")
    def _shape(self) -> TimeRange:
        if self.kind == "relative" and not self.last:
            raise ValueError("kind='relative' cần 'last', ví dụ '24h'")
        if self.kind == "absolute" and not (self.start and self.end):
            raise ValueError("kind='absolute' cần cả 'start' và 'end'")
        if self.start and self.end and self.start >= self.end:
            raise ValueError("'start' phải trước 'end'")
        return self


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    op: Op
    value: Union[str, int, float, bool, list[str], list[int], None] = None

    @model_validator(mode="after")
    def _value_shape(self) -> Filter:
        if self.op in {"is_empty", "is_not_empty"}:
            if self.value is not None:
                raise ValueError(f"op '{self.op}' không nhận 'value'")
        elif self.value is None:
            raise ValueError(f"op '{self.op}' bắt buộc có 'value'")
        if self.op in {"in", "not_in"} and not isinstance(self.value, list):
            raise ValueError(f"op '{self.op}' cần 'value' là danh sách")
        if self.op == "between":
            if not (isinstance(self.value, list) and len(self.value) == 2):
                raise ValueError("op 'between' cần đúng 2 giá trị")
        return self


class Metric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agg: Agg
    field: str | None = None
    alias: str = Field(pattern=ALIAS_RE)
    condition: Filter | None = None        # chỉ dùng với agg='count_if'

    @model_validator(mode="after")
    def _needs_field(self) -> Metric:
        if self.agg not in {"count", "count_if", "rate_per_sec"} and not self.field:
            raise ValueError(f"agg='{self.agg}' bắt buộc có 'field'")
        if self.agg == "count_if" and self.condition is None:
            raise ValueError("agg='count_if' bắt buộc có 'condition'")
        if self.agg != "count_if" and self.condition is not None:
            raise ValueError("'condition' chỉ dùng với agg='count_if'")
        return self


class Having(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_alias: str
    op: Literal["gt", "gte", "lt", "lte", "eq"]
    value: float


class OrderBy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str                                # tên bí danh phép đếm hoặc cột gom nhóm
    direction: Literal["asc", "desc"] = "desc"


class ChartSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ChartType
    x: str
    y: list[str] = Field(min_length=1)
    series: str | None = None
    title: str = ""


class QueryIR(BaseModel):
    """Ý định truy vấn CHỈ TỔNG HỢP trên bảng sự kiện SOC."""

    model_config = ConfigDict(extra="forbid")

    intent: Intent
    table: Table = "soc_unified_events"
    metrics: list[Metric] = Field(min_length=1, max_length=5)
    dimensions: list[str] = Field(default_factory=list, max_length=3)
    time_range: TimeRange
    time_bucket: Bucket | None = None
    filters: list[Filter] = Field(default_factory=list, max_length=10)
    having: list[Having] = Field(default_factory=list, max_length=3)
    order_by: OrderBy | None = None
    limit: int = Field(default=100, ge=1, le=1000)
    chart: ChartSpec
    explanation: str = Field(max_length=600)   # tiếng Việt, hiện trên màn duyệt

    @model_validator(mode="after")
    def _coherent(self) -> QueryIR:
        """Bốn lỗi AI hay mắc nhất, bắt TRƯỚC khi chạm cơ sở dữ liệu.

        Mỗi lỗi ở đây tiết kiệm một vòng gọi AI và cho thông báo sửa chính xác.
        """
        if self.intent == "timeseries" and not self.time_bucket:
            raise ValueError("intent='timeseries' cần 'time_bucket'")

        aliases = [m.alias for m in self.metrics]
        dupes = {a for a in aliases if aliases.count(a) > 1}
        if dupes:
            raise ValueError(f"bí danh phép đếm bị trùng: {sorted(dupes)}")

        keys = set(aliases) | set(self.dimensions)
        if self.time_bucket:
            keys.add("ts")

        for h in self.having:
            if h.metric_alias not in set(aliases):
                raise ValueError(
                    f"having trỏ tới bí danh không tồn tại '{h.metric_alias}'; "
                    f"có: {sorted(aliases)}")

        if self.order_by and self.order_by.key not in keys:
            raise ValueError(
                f"order_by.key '{self.order_by.key}' không nằm trong các cột "
                f"sẽ sinh ra: {sorted(keys)}")

        if self.chart.x not in keys:
            raise ValueError(
                f"chart.x '{self.chart.x}' không nằm trong {sorted(keys)}")
        missing_y = [y for y in self.chart.y if y not in keys]
        if missing_y:
            raise ValueError(
                f"chart.y {missing_y} không nằm trong {sorted(keys)}")
        if self.chart.series and self.chart.series not in keys:
            raise ValueError(
                f"chart.series '{self.chart.series}' không nằm trong {sorted(keys)}")

        return self

    @property
    def output_columns(self) -> list[str]:
        """Tên các cột kết quả, đúng thứ tự SQL sẽ sinh ra."""
        cols = ["ts"] if self.time_bucket else []
        cols += list(self.dimensions)
        cols += [m.alias for m in self.metrics]
        return cols


class ClarifyResponse(BaseModel):
    """AI được phép trả về cái này thay vì phiếu, khi câu hỏi mơ hồ.

    Ví dụ "có gì bất thường không?" — không có cách nào dịch thành một truy vấn
    cụ thể. Hỏi lại tốt hơn là đoán bừa rồi trả về kết quả vô nghĩa.
    """

    model_config = ConfigDict(extra="forbid")

    needs_clarification: Literal[True] = True
    question: str = Field(max_length=400)
    suggestions: list[str] = Field(default_factory=list, max_length=4)


PlanResponse = Union[QueryIR, ClarifyResponse]


def describe_validation_error(exc: Exception) -> str:
    """Rút gọn lỗi pydantic thành thông báo cho AI sửa.

    Giữ đường dẫn trường và lý do, bỏ phần mô tả kiểu dài dòng — prompt sửa lỗi
    càng ngắn và càng đúng trọng tâm thì mô hình nhỏ càng dễ sửa đúng.
    """
    from pydantic import ValidationError

    if not isinstance(exc, ValidationError):
        return str(exc)[:400]

    lines = []
    for e in exc.errors()[:6]:
        loc = ".".join(str(x) for x in e["loc"]) or "(gốc)"
        msg = re.sub(r"\s+", " ", e["msg"]).strip()
        lines.append(f"  - {loc}: {msg}")
    return "Phiếu không hợp lệ:\n" + "\n".join(lines)
