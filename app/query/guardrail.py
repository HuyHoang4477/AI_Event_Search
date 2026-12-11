"""Bộ kiểm duyệt truy vấn — ba lớp (mục 5 của kế hoạch).

    Lớp 1  kiểm PHIẾU      chạy trước khi dịch; lỗi sửa được thì trả lại cho AI
    Lớp 2  kiểm CÂY CÚ PHÁP SQL  canh câu SQL do CON NGƯỜI sửa tay
    Lớp 3  CHỨNG MINH chỉ-tổng-hợp  nền của luận điểm chống rò rỉ

Lớp 4 nằm ở ClickHouse (readonly=1 + GRANT + ROW POLICY), xem 05_grants.sql.

Vì sao cần cả lớp 1 lẫn lớp 2 khi cả hai đều kiểm cùng một truy vấn: chúng canh
hai RANH GIỚI TIN CẬY khác nhau. Lớp 1 canh phiếu do AI sinh; lớp 2 canh câu SQL
do chuyên viên sửa tay ở màn hình duyệt (mục 4.7). Không có đường sửa SQL thì
lớp 2 quả thật là thừa — và hội đồng sẽ nói đúng như vậy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import sqlglot
from sqlglot import exp

from app.query.catalog import SchemaCatalog, needs_k_anonymity
from app.query.ir import QueryIR

DIALECT = "clickhouse"

Severity = Literal["repairable", "fatal"]


@dataclass
class Violation:
    code: str
    message: str
    layer: str
    severity: Severity = "repairable"
    path: str = ""

    def __str__(self) -> str:
        loc = f" ({self.path})" if self.path else ""
        return f"[{self.layer}/{self.code}]{loc} {self.message}"


@dataclass
class GuardrailReport:
    violations: list[Violation] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)
    canonical_sql: str = ""

    @property
    def passed(self) -> bool:
        return not self.violations

    @property
    def has_fatal(self) -> bool:
        return any(v.severity == "fatal" for v in self.violations)

    def repair_message(self) -> str:
        """Thông báo gửi lại cho AI sửa. Chỉ gồm lỗi sửa được."""
        rep = [v for v in self.violations if v.severity == "repairable"]
        if not rep:
            return ""
        return "Truy vấn bị chặn:\n" + "\n".join(f"  - {v}" for v in rep)

    def _ok(self, layer: str, rule: str) -> None:
        self.checks.append({"layer": layer, "rule": rule, "verdict": "pass"})

    def _fail(self, v: Violation) -> None:
        self.violations.append(v)
        self.checks.append({"layer": v.layer, "rule": v.code, "verdict": "fail"})


# ══════════════════════════════════════════════════════════════════════
# LỚP 1 — kiểm phiếu
# ══════════════════════════════════════════════════════════════════════

def validate_ir(ir: QueryIR, cat: SchemaCatalog, *,
                max_limit: int = 1000,
                require_time_bound: bool = True) -> GuardrailReport:
    r = GuardrailReport()
    table = ir.table

    if not cat.has_table(table):
        r._fail(Violation("FORBIDDEN_TABLE",
                          f"bảng '{table}' không nằm trong danh sách cho phép",
                          "L1", "fatal", "table"))
        return r
    r._ok("L1", "bảng nằm trong danh sách cho phép")

    def col(name: str):
        return cat.column(table, name)

    # Cột gom nhóm
    for i, d in enumerate(ir.dimensions):
        c = col(d)
        if c is None:
            near = cat.nearest(table, d)
            r._fail(Violation(
                "UNKNOWN_COLUMN",
                f"cột '{d}' không có trong {table}"
                + (f"; gần giống: {near}" if near else ""),
                "L1", "repairable", f"dimensions[{i}]"))
        elif c.is_text:
            # KHÔNG cho sửa lại. Gom nhóm theo cột văn bản là bản dump log thô
            # đội lốt GROUP BY — không thương lượng với mô hình về chuyện này.
            r._fail(Violation(
                "TEXT_DIMENSION",
                f"cột '{d}' là cột văn bản, không gom nhóm được. Cột văn bản "
                f"chỉ dùng để LỌC.",
                "L1", "fatal", f"dimensions[{i}]"))
    if ir.dimensions and not r.violations:
        r._ok("L1", "cột gom nhóm hợp lệ")

    # Phép đếm
    for i, m in enumerate(ir.metrics):
        if m.field is None:
            continue
        c = col(m.field)
        if c is None:
            near = cat.nearest(table, m.field)
            r._fail(Violation(
                "UNKNOWN_COLUMN",
                f"cột '{m.field}' không có trong {table}"
                + (f"; gần giống: {near}" if near else ""),
                "L1", "repairable", f"metrics[{i}].field"))
        elif m.agg not in c.allowed_aggs:
            r._fail(Violation(
                "AGG_NOT_ALLOWED",
                f"cột '{m.field}' (vai trò {c.role}) không dùng được phép "
                f"'{m.agg}'; chỉ nhận: {list(c.allowed_aggs)}",
                "L1", "repairable", f"metrics[{i}].agg"))
    r._ok("L1", "phép tính hợp lệ với kiểu cột")

    # Bộ lọc
    for i, f in enumerate(ir.filters):
        if f.field == "tenant_id":
            r._fail(Violation(
                "TENANT_FILTER",
                "không được lọc trên 'tenant_id': khách hàng xác định từ phiên "
                "đăng nhập, không phải từ truy vấn",
                "L1", "fatal", f"filters[{i}]"))
            continue
        c = col(f.field)
        if c is None:
            near = cat.nearest(table, f.field)
            r._fail(Violation(
                "UNKNOWN_COLUMN",
                f"cột '{f.field}' không có trong {table}"
                + (f"; gần giống: {near}" if near else ""),
                "L1", "repairable", f"filters[{i}].field"))
        elif f.op not in c.filter_ops:
            r._fail(Violation(
                "OP_NOT_ALLOWED",
                f"cột '{f.field}' (vai trò {c.role}) không dùng được phép lọc "
                f"'{f.op}'; chỉ nhận: {list(c.filter_ops)}",
                "L1", "repairable", f"filters[{i}].op"))
        elif (c.enum_values and isinstance(f.value, str)
              and f.value not in c.enum_values
              and f.value.lower() not in {v.lower() for v in c.enum_values}):
            r._fail(Violation(
                "ENUM_VALUE",
                f"cột '{f.field}' chỉ nhận {list(c.enum_values)}, "
                f"không nhận '{f.value}'",
                "L1", "repairable", f"filters[{i}].value"))
    r._ok("L1", "phép lọc hợp lệ")

    if ir.limit > max_limit:
        r._fail(Violation("LIMIT_TOO_LARGE",
                          f"LIMIT {ir.limit} vượt trần {max_limit}",
                          "L1", "repairable", "limit"))
    else:
        r._ok("L1", f"LIMIT <= {max_limit}")

    if require_time_bound and ir.time_range is None:
        r._fail(Violation("MISSING_TIME_BOUND",
                          "bắt buộc có khoảng thời gian", "L1", "repairable"))
    else:
        r._ok("L1", "có ràng buộc thời gian")

    return r


# ══════════════════════════════════════════════════════════════════════
# LỚP 2 — kiểm cây cú pháp SQL
# ══════════════════════════════════════════════════════════════════════

FORBIDDEN_NODES = (exp.Drop, exp.Create, exp.Alter, exp.Insert, exp.Update,
                   exp.Delete, exp.Command, exp.Use, exp.Grant, exp.TruncateTable)

# Danh sách hàm cho phép. Hai nhóm CỐ TÌNH vắng mặt:
#
#   url() file() s3() remote() mysql() jdbc()
#       hàm bảng của ClickHouse — cho phép đọc file trong máy hoặc gọi ra mạng
#       ngoài từ bên trong một câu "SELECT". Đây là đòn mà bộ kiểm duyệt SQL
#       chung chung sẽ bỏ sót, rất đáng nêu trong báo cáo.
#
#   groupArray() groupUniqArray() any() anyLast() argMax() argMin()
#       là hàm tổng hợp NHƯNG ghép lại được dòng thô. `groupArray(message)`
#       vượt qua mọi phép kiểm "có phải aggregate không" mà vẫn trả về nguyên
#       văn log.
ALLOWED_FUNCS = {
    "count", "uniqexact", "uniq", "sum", "avg", "min", "max",
    "quantile", "quantile(0.95)", "countif", "sumif", "avgif", "round",
    "tostartofminute", "tostartoffiveminutes", "tostartoffifteenminutes",
    "tostartofhour", "tostartofday", "tostartofinterval", "toyyyymm",
    "datediff", "greatest", "least", "ifnull", "coalesce", "if", "multiif",
    "ipv4numtostring", "toipv4", "isipaddressinrange",
    # B12: cột IP là IPv6 — đọc ra chữ bằng replaceRegexpOne(toString(ip), ...)
    "toipv6", "ipv6numtostring", "replaceregexpone", "regexpreplace",
    "tostring", "todatetime", "todatetime64", "touint16", "touint32", "touint64",
    "positioncaseinsensitive", "startswith", "lower", "upper", "trim",
    "arraydistinct", "arrayflatten",
    # Ten ma sqlglot dat cho cac node co kieu rieng.
    "anonymous", "anonymousaggfunc", "cast", "paren", "alias",
    "countif", "sumif", "avgif", "quantile", "position",
    "currenttimestamp", "currentdate", "timestamptrunc", "datetrunc",
    "startswith", "lower", "upper", "trim", "round", "greatest",
    "least", "coalesce", "if", "case", "div", "mod",
    # Ham thoi gian: vo hai (khong doc du lieu, khong tac dung phu).
    # Bo dich khong sinh ra chung — no dung moc thoi gian tuyet doi tu
    # TimeAnchor — nhung chuyen vien sua SQL tay se viet now() rat tu
    # nhien, va chan lai la chan nham.
    "now", "now64", "today", "yesterday", "tostartofweek",
    "tostartofmonth", "addhours", "adddays", "subtracthours",
    "subtractdays", "interval",
}

# Hàm tổng hợp hợp lệ — dùng cho luật R1/R3 của lớp 3.
AGG_FUNC_NAMES = {"count", "uniqexact", "uniq", "sum", "avg", "min", "max",
                  "quantile", "quantile(0.95)", "countif", "sumif", "avgif"}

# Cam TUONG MINH, khong dua vao viec "khong co trong danh sach cho phep".
# Day deu la ham TONG HOP hop le — chung vuot qua moi phep kiem "co phai
# aggregate khong" — nhung chung ghep lai duoc nguyen van dong log:
#     SELECT groupArray(message) FROM ...   -> tra ve nguyen 1000 dong log
_DENY = ["grouparray", "groupuniqarray", "grouparrayinsertat",
         "any", "anyvalue", "anylast", "anyheavy",
         "argmax", "argmin", "topk", "topkweighted",
         # Ham bang: doc file trong may hoac goi ra mang ngoai tu trong SELECT
         "url", "file", "s3", "remote", "remotesecure", "mysql", "postgresql",
         "jdbc", "odbc", "hdfs", "executable", "cluster", "clusterallreplicas",
         "input", "generaterandom", "dictget", "dictgetordefault"]
DENIED_FUNCS = set(_DENY)
AGG_NODES = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)


# sqlglot bieu dien ham theo HAI cach khac nhau, va bo duyet phai bat ca hai:
#   Anonymous / AnonymousAggFunc  -> ten ham nam o thuoc tinh `this`
#                                    (uniqExact, groupArray, toIPv4...)
#   Node co kieu rieng             -> ten nam o `key`
#                                    (Count, Sum, AnyValue, ArgMax...)
#
# Da vap: chi duyet exp.Anonymous thi `groupArray(message)` va `any(message)`
# LOT QUA — ca hai deu ghep lai duoc nguyen van dong log.
_ANON_TYPES = (exp.Anonymous, exp.AnonymousAggFunc)

# Toán tử — bỏ qua khi kiểm danh sách hàm.
_OPERATOR_NODES = (exp.Connector, exp.Binary, exp.Unary, exp.Predicate,
                   exp.Between, exp.In, exp.Is, exp.Not, exp.Paren)


def _func_name(node: exp.Expression) -> str:
    if isinstance(node, _ANON_TYPES):
        return str(node.this).split("(")[0].lower()
    return str(getattr(node, "key", type(node).__name__)).lower()


def validate_sql(sql: str, allowed_tables: set[str], *,
                 max_limit: int = 1000,
                 require_time_bound: bool = True) -> GuardrailReport:
    r = GuardrailReport()

    # (a) đúng MỘT câu lệnh — giết stacked query và "; DROP ..." ở đuôi
    try:
        stmts = [s for s in sqlglot.parse(sql, dialect=DIALECT) if s is not None]
    except sqlglot.ParseError as e:
        r._fail(Violation("PARSE_ERROR", str(e)[:200], "L2", "repairable"))
        return r
    if len(stmts) != 1:
        r._fail(Violation("MULTI_STATEMENT",
                          f"chỉ cho phép 1 câu lệnh, nhận được {len(stmts)}",
                          "L2", "fatal"))
        return r
    root = stmts[0]
    r._ok("L2", "đúng một câu lệnh")

    # (b) phải là lệnh đọc
    if not isinstance(root, (exp.Select, exp.Union, exp.Subquery)):
        r._fail(Violation("NOT_A_SELECT",
                          f"câu lệnh gốc là {type(root).__name__}, không phải SELECT",
                          "L2", "fatal"))
        return r
    r._ok("L2", "là lệnh đọc")

    # (c) không DDL/DML ở BẤT KỲ độ sâu nào, kể cả trong truy vấn con
    for node in root.walk():
        if isinstance(node, FORBIDDEN_NODES):
            r._fail(Violation("FORBIDDEN_STATEMENT",
                              f"không cho phép {type(node).__name__}",
                              "L2", "fatal"))
    r._ok("L2", "không có lệnh ghi ở mọi độ sâu")

    # (d) mọi bảng đều nằm trong danh sách cho phép
    for tbl in root.find_all(exp.Table):
        name = f"{tbl.db}.{tbl.name}" if tbl.db else tbl.name
        if name not in allowed_tables and tbl.name not in allowed_tables:
            r._fail(Violation("FORBIDDEN_TABLE",
                              f"bảng '{name}' không được phép truy cập",
                              "L2", "fatal"))
    r._ok("L2", "bảng nằm trong danh sách cho phép")

    # (e) không SELECT * — nổ cột là rò dòng thô
    if root.find(exp.Star):
        r._fail(Violation("STAR_PROJECTION",
                          "không cho phép SELECT *; hãy nêu tên từng cột tổng hợp",
                          "L2", "repairable"))
    else:
        r._ok("L2", "không có SELECT *")

    # (f) hàm nằm trong danh sách cho phép
    for fn in root.find_all(exp.Func):
        # Toán tử logic và so sánh cũng là lớp con của exp.Func trong sqlglot,
        # nhưng chúng không phải "hàm" theo nghĩa cần kiểm duyệt.
        if isinstance(fn, _OPERATOR_NODES):
            continue
        name = _func_name(fn)
        if name in DENIED_FUNCS:
            r._fail(Violation(
                "FORBIDDEN_FUNCTION",
                f"hàm '{name}' bị cấm: nó là hàm tổng hợp nhưng ghép lại được "
                f"nguyên văn dòng log",
                "L2", "fatal"))
            continue
        if name not in ALLOWED_FUNCS:
            r._fail(Violation(
                "FORBIDDEN_FUNCTION",
                f"hàm '{name}' không nằm trong danh sách cho phép",
                "L2", "fatal"))
    r._ok("L2", "hàm nằm trong danh sách cho phép")

    # (g) bắt buộc có LIMIT, có chặn trên
    lim = root.args.get("limit")
    if lim is None:
        r._fail(Violation("MISSING_LIMIT", "bắt buộc có LIMIT",
                          "L2", "repairable"))
    else:
        try:
            n = int(lim.expression.this)
            if n > max_limit:
                r._fail(Violation("LIMIT_TOO_LARGE",
                                  f"LIMIT {n} vượt trần {max_limit}",
                                  "L2", "repairable"))
            else:
                r._ok("L2", f"LIMIT <= {max_limit}")
        except (AttributeError, ValueError):
            r._fail(Violation("MISSING_LIMIT", "không đọc được LIMIT",
                              "L2", "repairable"))

    # (h) bắt buộc có ràng buộc thời gian
    if require_time_bound and not _has_time_bound(root):
        r._fail(Violation("MISSING_TIME_BOUND",
                          "truy vấn phải giới hạn theo 'timestamp' hoặc 'bucket'",
                          "L2", "repairable"))
    else:
        r._ok("L2", "có ràng buộc thời gian")

    # (i) CHUẨN HOÁ: in lại SQL từ chính cây vừa kiểm.
    # Điểm này đáng nhấn trong báo cáo. Một bộ kiểm duyệt đọc chuỗi A rồi chạy
    # chuỗi A thì dễ bị lừa nếu thư viện phân tích hiểu khác ClickHouse hiểu.
    # Chạy `root.sql()` nghĩa là THỨ ĐÃ KIỂM và THỨ ĐEM CHẠY là một.
    # comments=False: loai bo chu thich. Do la cho de giau ky tu la
    # va tao khac biet giua bo phan tich cua ta voi cua ClickHouse.
    r.canonical_sql = root.sql(dialect=DIALECT, comments=False)
    r._ok("L2", "đã chuẩn hoá lại từ cây cú pháp")
    return r


def _has_time_bound(root: exp.Expression) -> bool:
    where = root.args.get("where")
    if where is None:
        return False
    for node in where.walk():
        if isinstance(node, exp.Column) and node.name in {"timestamp", "bucket",
                                                          "event_end"}:
            return True
    return False


# ══════════════════════════════════════════════════════════════════════
# LỚP 3 — chứng minh chỉ trả về số liệu tổng hợp
# ══════════════════════════════════════════════════════════════════════

def _is_aggregate(node: exp.Expression) -> bool:
    if isinstance(node, AGG_NODES):
        return True
    if isinstance(node, (exp.Func, *_ANON_TYPES)) and _func_name(node) in AGG_FUNC_NAMES:
        return True
    if isinstance(node, exp.Quantile):
        return True
    # Biểu thức bọc quanh một aggregate vẫn tính là aggregate:
    # round(avg(x), 1), count() / 60, ...
    if isinstance(node, (exp.Div, exp.Mul, exp.Add, exp.Sub, exp.Paren)):
        return any(_is_aggregate(c) for c in node.iter_expressions())
    if isinstance(node, exp.Anonymous) or isinstance(node, exp.Func):
        return any(_is_aggregate(c) for c in node.iter_expressions())
    return False


def assert_aggregate_only(sql: str, cat: SchemaCatalog, table: str, *,
                          k_anonymity_min: int = 5) -> GuardrailReport:
    """Chứng minh từ CÂY CÚ PHÁP rằng mọi ô kết quả đều là số tổng hợp.

    Ba luật, mỗi luật kiểm được độc lập.
    """
    r = GuardrailReport()
    try:
        root = sqlglot.parse_one(sql, dialect=DIALECT)
    except sqlglot.ParseError as e:
        r._fail(Violation("PARSE_ERROR", str(e)[:200], "L3", "repairable"))
        return r

    group = root.args.get("group")
    group_exprs = group.expressions if group else []
    group_keys = {e.alias_or_name for e in group_exprs}

    projections = root.expressions

    # R1 — mọi cột trả về là aggregate, hoặc là cột đã khai báo gom nhóm
    for p in projections:
        inner = p.this if isinstance(p, exp.Alias) else p
        if _is_aggregate(inner):
            continue
        if p.alias_or_name in group_keys:
            continue
        if any(inner.sql() == g.sql() for g in group_exprs):
            continue
        r._fail(Violation(
            "NON_AGGREGATE_PROJECTION",
            f"cột '{p.sql(dialect=DIALECT)[:60]}' không phải phép tính tổng "
            f"hợp và cũng không nằm trong GROUP BY",
            "L3", "fatal"))
    r._ok("L3", "mọi cột trả về là số tổng hợp hoặc cột gom nhóm")

    # R3 — phải có ÍT NHẤT MỘT aggregate.
    # Luật tinh tế nhất. Câu này thoả R1 mà vẫn là bản sao nguyên văn 1000
    # dòng log:
    #     SELECT source_ip, message FROM t GROUP BY source_ip, message LIMIT 1000
    # "GROUP BY" ở đây chỉ là bộ cánh; không có phép đếm nào cả.
    if not any(_is_aggregate(p.this if isinstance(p, exp.Alias) else p)
               for p in projections):
        r._fail(Violation(
            "NO_AGGREGATE",
            "truy vấn không có phép tính tổng hợp nào — một GROUP BY thuần "
            "chính là SELECT DISTINCT, tức bản dump giá trị thô",
            "L3", "fatal"))
    else:
        r._ok("L3", "có ít nhất một phép tính tổng hợp")

    # R2 — gom nhóm theo cột định danh thì bắt buộc HAVING count() >= k
    ident = [k for k in group_keys
             if (c := cat.column(table, k)) is not None and c.is_identifier]
    if ident and not needs_k_anonymity(table):
        r._ok("L3", f"bảng {table} đã là số liệu tổng hợp sẵn, "
                    f"không cần k-anonymity")
    elif ident:
        if _has_count_floor(root, k_anonymity_min):
            r._ok("L3", f"có HAVING count() >= {k_anonymity_min}")
        else:
            r._fail(Violation(
                "K_ANONYMITY_MISSING",
                f"gom nhóm theo cột định danh {ident} bắt buộc kèm "
                f"HAVING count() >= {k_anonymity_min}",
                "L3", "repairable"))
    else:
        r._ok("L3", "không gom nhóm theo cột định danh")

    # Cột văn bản không được nằm trong GROUP BY — chốt cùng với R3.
    for k in group_keys:
        c = cat.column(table, k)
        if c is not None and c.is_text:
            r._fail(Violation(
                "TEXT_DIMENSION",
                f"cột văn bản '{k}' không được nằm trong GROUP BY",
                "L3", "fatal"))

    return r


def _has_count_floor(root: exp.Expression, k: int) -> bool:
    having = root.args.get("having")
    if having is None:
        return False
    for node in having.walk():
        if isinstance(node, (exp.GTE, exp.GT)):
            left = node.this
            right = node.expression
            if _is_aggregate(left) and isinstance(right, exp.Literal):
                try:
                    bound = float(right.this)
                except (TypeError, ValueError):
                    continue
                if bound >= (k if isinstance(node, exp.GTE) else k - 1):
                    return True
    return False


# ══════════════════════════════════════════════════════════════════════
# CHẠY CẢ BA LỚP
# ══════════════════════════════════════════════════════════════════════

def check_all(sql: str, cat: SchemaCatalog, table: str, *,
              allowed_tables: set[str],
              k_anonymity_min: int = 5,
              max_limit: int = 1000,
              require_time_bound: bool = True) -> GuardrailReport:
    """Dùng cho câu SQL do CHUYÊN VIÊN sửa tay ở màn hình duyệt (mục 4.7)."""
    r2 = validate_sql(sql, allowed_tables, max_limit=max_limit,
                      require_time_bound=require_time_bound)
    if r2.has_fatal:
        return r2

    # Kiểm lớp 3 trên câu ĐÃ CHUẨN HOÁ, không phải chuỗi gốc.
    r3 = assert_aggregate_only(r2.canonical_sql or sql, cat, table,
                               k_anonymity_min=k_anonymity_min)
    merged = GuardrailReport(
        violations=r2.violations + r3.violations,
        checks=r2.checks + r3.checks,
        canonical_sql=r2.canonical_sql,
    )
    return merged
