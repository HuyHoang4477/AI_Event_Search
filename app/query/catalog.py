"""Danh mục cột — thứ AI được phép biết, và thứ bộ kiểm duyệt dựa vào.

Sinh từ `app/data/schema.py` chứ không khai báo lại, để không bao giờ lệch nhau.

Danh mục làm hai việc:
  1. Dựng khối mô tả cột đưa vào prompt của Data Agent
  2. Là cơ sở cưỡng chế của bộ kiểm duyệt lớp 1 (mục 5)

Vai trò cột quyết định AI được làm gì:

  identifier  gom nhóm được, NHƯNG phải kèm HAVING count() >= k
  measure     tính toán số học
  dimension   gom nhóm tự do
  text        CHỈ lọc — gom nhóm theo cột text là bản dump log thô đội lốt GROUP BY
  meta        AI không thấy
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from app.data.schema import BY_NAME, COLUMNS, Column, Role

# Bảng và view mà phiếu truy vấn được phép nhắc tới, kèm mô tả cho AI.
# Bảng đáp án `eval_ground_truth`, bảng bản ghi gốc `event_raw` và khu khám
# phá `raw_staging` CỐ TÌNH vắng mặt — bốn lớp chặn ở mục 3.5 của kế hoạch.
TABLES: dict[str, str] = {
    "soc_unified_events":
        "Bảng sự kiện chính, mọi loại log đã chuẩn hoá về cùng bộ cột.",
    "v_auth_1m":
        "Đếm sẵn theo phút: số lần đăng nhập hỏng/thành công theo (IP nguồn, "
        "máy đích). Dùng cho T1110 dò mật khẩu và T1078 chiếm tài khoản.",
    "v_scan_1m":
        "Đếm sẵn theo phút: số cổng đích và đường dẫn URL khác nhau theo IP "
        "nguồn. Dùng cho T1046 rà quét.",
    "v_session_1m":
        "Đếm sẵn theo phút, gom theo (IP nguồn, máy đích) qua MỌI loại sự "
        "kiện. Dùng để nối chuỗi tấn công nhiều giai đoạn.",
    "v_auth_events":
        "Chỉ sự kiện xác thực, 17 cột liên quan.",
    "v_network_events":
        "Chỉ sự kiện mạng và web.",
    "v_process_events":
        "Chỉ sự kiện tiến trình.",
}

# Cột của các view đếm sẵn — chúng KHÔNG nằm trong app/data/schema.py vì đó là
# cột kết quả tổng hợp, không phải cột sự kiện.
GOLD_COLUMNS: dict[str, dict[str, str]] = {
    "v_auth_1m": {
        "bucket": "dimension", "tenant_id": "meta", "source_system": "dimension",
        "source_ip": "identifier", "host_name": "identifier",
        "service": "dimension",
        "attempts": "measure", "failures": "measure", "successes": "measure",
        "distinct_users": "measure",
        "failed_users": "text", "success_users": "text",
        "unknown_user_failures": "measure", "bad_password_failures": "measure",
        "distinct_src_ports": "measure",
    },
    "v_scan_1m": {
        "bucket": "dimension", "tenant_id": "meta", "source_system": "dimension",
        "source_ip": "identifier",
        "distinct_dst_ports": "measure", "distinct_dst_hosts": "measure",
        "distinct_url_paths": "measure", "event_count": "measure",
        "unanswered": "measure", "http_404_count": "measure",
        "total_src_bytes": "measure", "avg_src_bytes": "measure",
    },
    "v_session_1m": {
        "bucket": "dimension", "tenant_id": "meta",
        "source_system": "dimension",
        "source_ip": "identifier", "host_name": "identifier",
        "events_total": "measure", "events_auth": "measure",
        "events_network": "measure", "events_web": "measure",
        "events_process": "measure",
        "auth_failures": "measure", "auth_successes": "measure",
        "distinct_dst_ports": "measure", "distinct_url_paths": "measure",
        "distinct_users": "measure",
        "first_seen": "dimension", "last_seen": "dimension",
    },
}

# Bang DA la so lieu tong hop san. Moi dong la "IP nay, phut nay, N lan thu"
# — khong phai mot su kien ca the.
#
# Luat k-anonymity CHI ap cho bang su kien GOC. Ap cho bang dem san la sai:
# "count() >= 5" o do nghia la "chi hien IP nao xuat hien o >= 5 phut khac
# nhau", mot rang buoc vo nghia se GIAU MAT tan cong that (mot dot quet cong
# don trong mot phut se bi loai).
#
# Luat nam o DAY, va ca bo dich SQL lan bo kiem duyet lop 3 deu doc tu day —
# de hai ben khong the lech nhau. Da vap: bo dich khong chen HAVING con lop 3
# lai doi co, nen truy van tren bang dem san bi khoa chet.
PRE_AGGREGATED_TABLES = {"v_scan_1m", "v_auth_1m", "v_session_1m"}


def needs_k_anonymity(table: str) -> bool:
    return table not in PRE_AGGREGATED_TABLES


_AGGS_BY_ROLE = {
    "time": ("min", "max", "count"),
    "identifier": ("count_distinct", "count"),
    "dimension": ("count_distinct", "count"),
    "measure": ("sum", "avg", "min", "max", "p95", "count", "count_distinct"),
    "text": (),
    "meta": (),
}
_OPS_BY_ROLE = {
    "time": ("between", "gte", "lte"),
    "identifier": ("eq", "neq", "in", "not_in", "cidr", "is_empty", "is_not_empty"),
    "dimension": ("eq", "neq", "in", "not_in", "gt", "gte", "lt", "lte",
                  "between", "is_empty", "is_not_empty"),
    "measure": ("eq", "neq", "gt", "gte", "lt", "lte", "between"),
    "text": ("contains", "starts_with", "eq", "neq", "is_empty", "is_not_empty"),
    "meta": (),
}


@dataclass(frozen=True)
class CatalogColumn:
    name: str
    table: str
    ch_type: str
    role: str
    description: str
    allowed_aggs: tuple[str, ...]
    filter_ops: tuple[str, ...]
    enum_values: tuple[str, ...] = ()
    examples: tuple[str, ...] = ()

    @property
    def is_identifier(self) -> bool:
        return self.role == "identifier"

    @property
    def is_text(self) -> bool:
        return self.role == "text"


class SchemaCatalog:
    def __init__(self) -> None:
        self._cols: dict[tuple[str, str], CatalogColumn] = {}

        for c in COLUMNS:
            if not c.llm_visible:
                continue
            self._add(self._from_schema(c, "soc_unified_events"))

        # Ba view theo loại sự kiện dùng lại đúng cột của bảng chính.
        view_filters = {
            "v_auth_events": {"authentication"},
            "v_network_events": {"network", "web"},
            "v_process_events": {"process", "file"},
        }
        for view in view_filters:
            for c in COLUMNS:
                if c.llm_visible:
                    self._add(self._from_schema(c, view))

        for view, cols in GOLD_COLUMNS.items():
            for name, role in cols.items():
                if role == "meta":
                    continue
                self._add(CatalogColumn(
                    name=name, table=view, ch_type="", role=role,
                    description=_gold_desc(view, name),
                    allowed_aggs=_AGGS_BY_ROLE[role],
                    filter_ops=_OPS_BY_ROLE[role],
                ))

    # ── dựng ────────────────────────────────────────────────────────
    @staticmethod
    def _from_schema(c: Column, table: str) -> CatalogColumn:
        return CatalogColumn(
            name=c.name, table=table, ch_type=c.ch_type, role=c.role.value,
            description=c.description,
            allowed_aggs=c.allowed_aggs, filter_ops=c.filter_ops,
            enum_values=c.enum_values, examples=c.examples,
        )

    def _add(self, col: CatalogColumn) -> None:
        self._cols[(col.table, col.name)] = col

    # ── tra cứu ─────────────────────────────────────────────────────
    def has_table(self, table: str) -> bool:
        return table in TABLES

    def column(self, table: str, name: str) -> CatalogColumn | None:
        return self._cols.get((table, name))

    def columns_of(self, table: str) -> list[CatalogColumn]:
        return [c for (t, _), c in self._cols.items() if t == table]

    def nearest(self, table: str, name: str, k: int = 4) -> list[str]:
        """Gợi ý cột gần đúng khi AI gõ sai tên.

        Đưa vào thông báo sửa lỗi để mô hình nhỏ sửa đúng ngay lần sau, thay vì
        đoán mò tiếp.
        """
        import difflib
        pool = [c.name for c in self.columns_of(table)]
        return difflib.get_close_matches(name, pool, n=k, cutoff=0.5)

    # ── prompt ──────────────────────────────────────────────────────
    def to_prompt_block(self, table: str) -> str:
        """Khối mô tả cột đưa vào prompt của Data Agent.

        Gom theo vai trò chứ không liệt kê phẳng: mô hình cần biết cột nào gom
        nhóm được, cột nào chỉ lọc được — đó là thông tin quyết định, quan
        trọng hơn cả kiểu dữ liệu.
        """
        cols = self.columns_of(table)
        if not cols:
            return f"(không có bảng '{table}')"

        out = [f"BẢNG {table} — {TABLES.get(table, '')}", ""]
        labels = {
            "time": "CỘT THỜI GIAN",
            "identifier": "CỘT ĐỊNH DANH (gom nhóm được, nhưng bắt buộc kèm "
                          "HAVING count() >= 5)",
            "dimension": "CỘT PHÂN NHÓM (gom nhóm tự do)",
            "measure": "CỘT SỐ ĐO (tính toán được)",
            "text": "CỘT VĂN BẢN — CHỈ LỌC ĐƯỢC, KHÔNG gom nhóm được",
        }
        for role in ("time", "identifier", "dimension", "measure", "text"):
            group = [c for c in cols if c.role == role]
            if not group:
                continue
            out.append(labels[role])
            for c in sorted(group, key=lambda x: x.name):
                line = f"  {c.name}"
                if c.enum_values:
                    vals = ", ".join(f"'{v}'" for v in c.enum_values if v)
                    line += f" [chỉ nhận: {vals}, hoặc '' nếu nguồn không có]"
                elif c.examples:
                    line += f" [ví dụ: {', '.join(c.examples[:3])}]"
                if c.description:
                    line += f" — {c.description.splitlines()[0]}"
                out.append(line)
            out.append("")
        return "\n".join(out).rstrip()

    def to_json(self) -> list[dict[str, Any]]:
        return [
            {
                "table": c.table, "name": c.name, "type": c.ch_type,
                "role": c.role, "description": c.description,
                "allowed_aggs": list(c.allowed_aggs),
                "filter_ops": list(c.filter_ops),
                **({"enum_values": list(c.enum_values)} if c.enum_values else {}),
                **({"examples": list(c.examples)} if c.examples else {}),
            }
            for c in self._cols.values()
        ]


def _gold_desc(view: str, name: str) -> str:
    d = {
        "bucket": "Mốc thời gian, làm tròn xuống từng phút.",
        "failures": "Số lần xác thực thất bại.",
        "successes": "Số lần xác thực thành công.",
        "attempts": "Tổng số lần thử xác thực.",
        "distinct_users": "Số tài khoản khác nhau bị thử. Bằng 1 là dò mật "
                          "khẩu thường; nhiều hơn là rải mật khẩu.",
        "failed_users": "Danh sách tài khoản bị dò (tối đa 20).",
        "success_users": "Danh sách tài khoản đăng nhập THÀNH CÔNG — nếu có "
                         "giá trị ngay sau chuỗi thất bại thì là T1078.",
        "unknown_user_failures": "Số lần thất bại do tài khoản không tồn tại.",
        "bad_password_failures": "Số lần thất bại do sai mật khẩu.",
        "distinct_dst_ports": "Số cổng đích khác nhau bị chạm tới.",
        "distinct_url_paths": "Số đường dẫn URL khác nhau bị chạm tới.",
        "unanswered": "Số lần gõ cửa không được hồi đáp — chữ ký rà quét.",
        "http_404_count": "Số lần máy chủ trả về 404.",
        "event_count": "Tổng số sự kiện.",
        "events_auth": "Số sự kiện xác thực.",
        "events_network": "Số sự kiện mạng.",
        "events_web": "Số sự kiện web.",
        "auth_failures": "Số lần xác thực thất bại.",
        "auth_successes": "Số lần xác thực thành công.",
        "first_seen": "Sự kiện sớm nhất.",
        "last_seen": "Sự kiện muộn nhất.",
        "source_ip": "Địa chỉ IP nguồn.",
        "host_name": "Máy mà sự kiện xảy ra trên.",
        "service": "Dịch vụ bị nhắm tới (ssh, smb, rdp...).",
    }
    return d.get(name, "")


@lru_cache
def get_catalog() -> SchemaCatalog:
    return SchemaCatalog()


if __name__ == "__main__":
    import argparse
    import json
    import sys

    ap = argparse.ArgumentParser(description="Danh mục cột cho Data Agent")
    ap.add_argument("--table", default="soc_unified_events")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()

    cat = get_catalog()
    payload = (json.dumps(cat.to_json(), ensure_ascii=False, indent=2)
               if args.json else cat.to_prompt_block(args.table))
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload + "\n")
        print(f"Đã ghi {args.out}", file=sys.stderr)
    else:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(payload)
