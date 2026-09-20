"""Sinh bộ 60 câu hỏi chuẩn ra `eval/gold/nl2sql_gold.jsonl`.

    uv run python eval/build_gold.py

Vì sao sinh bằng script chứ không gõ tay một file JSONL khổng lồ: mỗi câu hỏi
đi kèm MỘT PHIẾU TRUY VẤN ĐÁP ÁN, và phiếu ấy phải hợp lệ với danh mục cột
thật. Viết bằng Python thì phiếu được kiểm ngay lúc sinh — sai tên cột là biết
liền, chứ không phải tới lúc chạy đánh giá mới phát hiện đáp án của mình sai.

## Hai con số phải báo cáo riêng

25 câu được đánh dấu `rag_example: true` và **chỉ 25 câu đó** được nạp vào kho
ví dụ mẫu của `search_examples`. 35 câu còn lại là **tập giữ kín**.

Lấy chính câu trong bộ chuẩn làm ví dụ mẫu cho nó là gian lận, và hội đồng sẽ
hỏi. Nên báo cáo tách đôi: điểm trên 25 câu "đã thấy" và điểm trên 35 câu "chưa
thấy". Chênh lệch giữa hai con số chính là mức độ RAG giúp được — một kết quả
nghiên cứu, không phải một con số marketing.
"""


from __future__ import annotations

# Windows dung cp1252 cho stdout khi ghi ra file, nen moi ky tu tieng Viet deu
# lam script chet voi UnicodeEncodeError — va no CHI chet luc chuyen huong ra
# file, khong chet khi in ra man hinh. Nghia la script chay tot luc thu, hong
# dung luc sinh bao cao.
#
# Tu dat UTF-8 o day thay vi bat nguoi dung nho dat PYTHONIOENCODING.
#
# Khoi nay phai nam SAU `from __future__ import annotations` — cau lenh do bat
# buoc la cau lenh dau tien cua file.
import sys as _sys

for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.query.catalog import get_catalog          # noqa: E402
from app.query.ir import QueryIR                   # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent / "gold" / "nl2sql_gold.jsonl"

Q: list[dict] = []


def q(qid: str, cat: str, question: str, ir: dict, *,
      lang: str = "vi", rag: bool = False, en: str = "") -> None:
    Q.append({"id": qid, "category": cat, "lang": lang, "question": question,
              "question_en": en, "rag_example": rag, "ir": ir})


def auth_ir(metrics, dims=None, *, intent="aggregate", last="24h",
            having=None, order=None, limit=100, chart=None, filters=None,
            bucket=None, expl="") -> dict:
    ir = {"intent": intent, "table": "v_auth_1m", "metrics": metrics,
          "dimensions": dims or [],
          "time_range": {"kind": "relative", "last": last},
          "filters": filters or [], "having": having or [],
          "limit": limit, "explanation": expl or "Thống kê đăng nhập",
          # Truc x mac dinh: chieu dau tien neu co, khong thi chinh bi danh
          # cua phep dem (phieu bat buoc chart.x phai la mot cot SE SINH RA).
          "chart": chart or {"type": "bar",
                             "x": (dims or [metrics[0]["alias"]])[0],
                             "y": [metrics[0]["alias"]]}}
    if order:
        ir["order_by"] = order
    if bucket:
        ir["time_bucket"] = bucket
    return ir


def scan_ir(metrics, dims=None, **kw) -> dict:
    ir = auth_ir(metrics, dims, **kw)
    ir["table"] = "v_scan_1m"
    return ir


def sess_ir(metrics, dims=None, **kw) -> dict:
    ir = auth_ir(metrics, dims, **kw)
    ir["table"] = "v_session_1m"
    return ir


def ev_ir(metrics, dims=None, **kw) -> dict:
    ir = auth_ir(metrics, dims, **kw)
    ir["table"] = "soc_unified_events"
    return ir


M = lambda agg, field, alias: {"agg": agg, "field": field, "alias": alias}  # noqa: E731
C = lambda agg, alias: {"agg": agg, "alias": alias}                          # noqa: E731
ORD = lambda k, d="desc": {"key": k, "direction": d}                         # noqa: E731

# ══════════════════════════════════════════════════════════════════════
# 1. THỐNG KÊ ĐƠN GIẢN (12 câu)
# ══════════════════════════════════════════════════════════════════════

q("q01", "aggregate", "Có bao nhiêu lần đăng nhập thất bại trong 24 giờ qua?",
  auth_ir([M("sum", "failures", "so_lan_hong")],
          expl="Tổng số lần đăng nhập thất bại trong 24 giờ qua",
          chart={"type": "bar", "x": "so_lan_hong", "y": ["so_lan_hong"]}),
  rag=True, en="How many failed logins in the last 24 hours?")

q("q02", "aggregate", "Tổng số lần đăng nhập thành công hôm qua là bao nhiêu?",
  auth_ir([M("sum", "successes", "so_lan_thanh_cong")],
          expl="Tổng số lần đăng nhập thành công trong 24 giờ qua",
          chart={"type": "bar", "x": "so_lan_thanh_cong", "y": ["so_lan_thanh_cong"]}))

q("q03", "aggregate", "Có bao nhiêu sự kiện web trong 24 giờ qua?",
  sess_ir([M("sum", "events_web", "su_kien_web")],
          expl="Tổng số sự kiện web trong 24 giờ qua",
          chart={"type": "bar", "x": "su_kien_web", "y": ["su_kien_web"]}))

q("q04", "aggregate", "Tổng số sự kiện ghi nhận được trong 7 ngày qua?",
  sess_ir([M("sum", "events_total", "tong_su_kien")], last="7d",
          expl="Tổng số sự kiện trong 7 ngày qua",
          chart={"type": "bar", "x": "tong_su_kien", "y": ["tong_su_kien"]}),
  rag=True)

q("q05", "aggregate", "Có bao nhiêu lần đăng nhập hỏng vì sai mật khẩu?",
  auth_ir([M("sum", "bad_password_failures", "sai_mat_khau")],
          expl="Số lần đăng nhập hỏng do sai mật khẩu",
          chart={"type": "bar", "x": "sai_mat_khau", "y": ["sai_mat_khau"]}))

q("q06", "aggregate", "Bao nhiêu lần đăng nhập hỏng vì tài khoản không tồn tại?",
  auth_ir([M("sum", "unknown_user_failures", "tai_khoan_la")],
          expl="Số lần đăng nhập hỏng do tài khoản không tồn tại",
          chart={"type": "bar", "x": "tai_khoan_la", "y": ["tai_khoan_la"]}),
  rag=True)

q("q07", "aggregate", "Có bao nhiêu request trả về mã 404 trong 24 giờ qua?",
  scan_ir([M("sum", "http_404_count", "so_404")],
          expl="Tổng số request trả về 404",
          chart={"type": "bar", "x": "so_404", "y": ["so_404"]}))

q("q08", "aggregate", "Tổng số byte mà các nguồn đã gửi đi là bao nhiêu?",
  scan_ir([M("sum", "total_src_bytes", "tong_byte")],
          expl="Tổng số byte gửi đi từ các IP nguồn",
          chart={"type": "bar", "x": "tong_byte", "y": ["tong_byte"]}))

q("q09", "aggregate", "Có bao nhiêu IP nguồn khác nhau đã đăng nhập hỏng?",
  auth_ir([C("count_distinct_source_ip", "so_ip") if False else
           M("count_distinct", "source_ip", "so_ip")],
          expl="Đếm số IP nguồn khác nhau có đăng nhập hỏng",
          filters=[{"field": "failures", "op": "gt", "value": 0}],
          chart={"type": "bar", "x": "so_ip", "y": ["so_ip"]}),
  rag=True)

q("q10", "aggregate", "Có bao nhiêu máy chủ ghi nhận sự kiện đăng nhập?",
  auth_ir([M("count_distinct", "host_name", "so_may")],
          expl="Đếm số máy chủ khác nhau có sự kiện đăng nhập",
          chart={"type": "bar", "x": "so_may", "y": ["so_may"]}))

q("q11", "aggregate", "Số lần thử đăng nhập trung bình mỗi phút là bao nhiêu?",
  auth_ir([M("avg", "attempts", "trung_binh")],
          expl="Số lần thử đăng nhập trung bình mỗi phút",
          chart={"type": "bar", "x": "trung_binh", "y": ["trung_binh"]}))

q("q12", "aggregate", "Số cổng đích nhiều nhất mà một IP đã chạm tới là bao nhiêu?",
  scan_ir([M("max", "distinct_dst_ports", "cong_nhieu_nhat")],
          expl="Số cổng đích lớn nhất mà một IP chạm tới",
          chart={"type": "bar", "x": "cong_nhieu_nhat", "y": ["cong_nhieu_nhat"]}))

# ══════════════════════════════════════════════════════════════════════
# 2. TOP-N (12 câu)
# ══════════════════════════════════════════════════════════════════════

q("q13", "topn", "IP nào đăng nhập hỏng nhiều nhất?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", order=ORD("so_lan_hong"), limit=10,
          expl="Top IP nguồn có nhiều lần đăng nhập hỏng nhất"),
  rag=True, en="Which source IP has the most failed logins?")

q("q14", "topn",
  "IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công?",
  auth_ir([M("sum", "failures", "so_lan_hong"),
           M("sum", "successes", "so_lan_thanh_cong")],
          ["source_ip", "host_name"], intent="topn",
          having=[{"metric_alias": "so_lan_hong", "op": "gte", "value": 20},
                  {"metric_alias": "so_lan_thanh_cong", "op": "gt", "value": 0}],
          order=ORD("so_lan_hong"), limit=10,
          expl="IP vừa dò mật khẩu vừa đăng nhập thành công — dấu hiệu chiếm "
               "được tài khoản"),
  rag=True, en="Which IP had many failed logins then a successful one?")

q("q15", "topn", "Top 10 máy chủ bị đăng nhập hỏng nhiều nhất",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["host_name"],
          intent="topn", order=ORD("so_lan_hong"), limit=10,
          expl="Top máy chủ bị đăng nhập hỏng nhiều nhất"),
  rag=True)

q("q16", "topn", "IP nào quét nhiều cổng khác nhau nhất?",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong")], ["source_ip"],
          intent="topn", order=ORD("so_cong"), limit=10,
          expl="Top IP chạm tới nhiều cổng đích khác nhau nhất"),
  rag=True, en="Which IP scanned the most distinct ports?")

q("q17", "topn", "IP nào truy cập nhiều đường dẫn web khác nhau nhất?",
  scan_ir([M("sum", "distinct_url_paths", "so_duong_dan")], ["source_ip"],
          intent="topn", order=ORD("so_duong_dan"), limit=10,
          expl="Top IP truy cập nhiều đường dẫn URL khác nhau nhất"),
  rag=True)

q("q18", "topn", "Dịch vụ nào bị tấn công đăng nhập nhiều nhất?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["service"],
          intent="topn", order=ORD("so_lan_hong"), limit=10,
          expl="Dịch vụ bị dò mật khẩu nhiều nhất",
          chart={"type": "bar", "x": "service", "y": ["so_lan_hong"]}))

q("q19", "topn", "Nguồn log nào sinh nhiều sự kiện nhất?",
  sess_ir([M("sum", "events_total", "so_su_kien")], ["source_system"],
          intent="topn", order=ORD("so_su_kien"), limit=10,
          expl="Nguồn log sinh nhiều sự kiện nhất",
          chart={"type": "bar", "x": "source_system", "y": ["so_su_kien"]}))

q("q20", "topn", "Top 5 IP có nhiều request 404 nhất",
  scan_ir([M("sum", "http_404_count", "so_404")], ["source_ip"],
          intent="topn", order=ORD("so_404"), limit=5,
          expl="Top IP nhận nhiều mã 404 nhất"))

q("q21", "topn", "IP nào thử nhiều tài khoản khác nhau nhất?",
  auth_ir([M("max", "distinct_users", "so_tai_khoan")], ["source_ip"],
          intent="topn", order=ORD("so_tai_khoan"), limit=10,
          expl="IP thử nhiều tài khoản khác nhau — dấu hiệu rải mật khẩu"),
  rag=True)

q("q22", "topn", "Máy nào có nhiều sự kiện đăng nhập thành công nhất?",
  sess_ir([M("sum", "auth_successes", "thanh_cong")], ["host_name"],
          intent="topn", order=ORD("thanh_cong"), limit=10,
          expl="Máy có nhiều lượt đăng nhập thành công nhất",
          chart={"type": "bar", "x": "host_name", "y": ["thanh_cong"]}))

q("q23", "topn", "IP nào gửi ít byte nhất nhưng chạm nhiều cổng nhất?",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong"),
           M("avg", "avg_src_bytes", "byte_trung_binh")], ["source_ip"],
          intent="topn", order=ORD("so_cong"), limit=10,
          expl="IP chạm nhiều cổng nhưng gửi rất ít byte — dấu hiệu máy quét"))

q("q24", "topn", "Top 3 cặp IP và máy chủ có nhiều lần thử đăng nhập nhất",
  auth_ir([M("sum", "attempts", "so_lan_thu")], ["source_ip", "host_name"],
          intent="topn", order=ORD("so_lan_thu"), limit=3,
          expl="Cặp IP nguồn và máy đích có nhiều lần thử đăng nhập nhất"))

# ══════════════════════════════════════════════════════════════════════
# 3. THEO THỜI GIAN (10 câu)
# ══════════════════════════════════════════════════════════════════════

q("q25", "timeseries", "Vẽ biểu đồ số lần đăng nhập hỏng theo từng giờ",
  auth_ir([M("sum", "failures", "so_lan_hong")], intent="timeseries",
          bucket="1h", expl="Số lần đăng nhập hỏng theo từng giờ",
          chart={"type": "line", "x": "ts", "y": ["so_lan_hong"]}),
  rag=True, en="Chart failed logins per hour")

q("q26", "timeseries", "Số sự kiện theo từng giờ trong 24 giờ qua",
  sess_ir([M("sum", "events_total", "so_su_kien")], intent="timeseries",
          bucket="1h", expl="Tổng sự kiện theo từng giờ",
          chart={"type": "line", "x": "ts", "y": ["so_su_kien"]}),
  rag=True)

q("q27", "timeseries", "So sánh số lần hỏng và thành công theo từng giờ",
  auth_ir([M("sum", "failures", "so_lan_hong"),
           M("sum", "successes", "so_lan_thanh_cong")],
          intent="timeseries", bucket="1h",
          expl="So sánh đăng nhập hỏng và thành công theo giờ",
          chart={"type": "line", "x": "ts",
                 "y": ["so_lan_hong", "so_lan_thanh_cong"]}),
  rag=True)

q("q28", "timeseries", "Số request 404 theo từng 15 phút",
  scan_ir([M("sum", "http_404_count", "so_404")], intent="timeseries",
          bucket="15m", expl="Số request 404 theo từng 15 phút",
          chart={"type": "line", "x": "ts", "y": ["so_404"]}))

q("q29", "timeseries", "Diễn biến số cổng bị quét theo thời gian",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong")], intent="timeseries",
          bucket="15m", expl="Số cổng bị chạm tới theo thời gian",
          chart={"type": "line", "x": "ts", "y": ["so_cong"]}))

q("q30", "timeseries", "Số lần đăng nhập hỏng theo giờ, tách theo máy chủ",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["host_name"],
          intent="timeseries", bucket="1h",
          expl="Đăng nhập hỏng theo giờ, tách theo máy chủ",
          chart={"type": "line", "x": "ts", "y": ["so_lan_hong"],
                 "series": "host_name"}),
  rag=True)

q("q31", "timeseries", "Lưu lượng byte gửi đi theo từng giờ",
  scan_ir([M("sum", "total_src_bytes", "tong_byte")], intent="timeseries",
          bucket="1h", expl="Tổng byte gửi đi theo giờ",
          chart={"type": "area", "x": "ts", "y": ["tong_byte"]}))

q("q32", "timeseries", "Số sự kiện đăng nhập theo từng 5 phút trong 6 giờ qua",
  sess_ir([M("sum", "events_auth", "su_kien_dang_nhap")], intent="timeseries",
          bucket="5m", last="6h",
          expl="Sự kiện đăng nhập theo từng 5 phút trong 6 giờ qua",
          chart={"type": "line", "x": "ts", "y": ["su_kien_dang_nhap"]}))

q("q33", "timeseries", "Biểu đồ sự kiện web theo ngày trong 7 ngày qua",
  sess_ir([M("sum", "events_web", "su_kien_web")], intent="timeseries",
          bucket="1d", last="7d", expl="Sự kiện web theo từng ngày",
          chart={"type": "bar", "x": "ts", "y": ["su_kien_web"]}))

q("q34", "timeseries", "Số tài khoản khác nhau bị thử theo từng giờ",
  auth_ir([M("max", "distinct_users", "so_tai_khoan")], intent="timeseries",
          bucket="1h", expl="Số tài khoản khác nhau bị thử theo giờ",
          chart={"type": "line", "x": "ts", "y": ["so_tai_khoan"]}))

# ══════════════════════════════════════════════════════════════════════
# 4. NHIỀU ĐIỀU KIỆN (8 câu)
# ══════════════════════════════════════════════════════════════════════

q("q35", "multi_filter", "IP nào có trên 20 lần đăng nhập hỏng?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", having=[{"metric_alias": "so_lan_hong",
                                  "op": "gt", "value": 20}],
          order=ORD("so_lan_hong"),
          expl="IP có hơn 20 lần đăng nhập hỏng"),
  rag=True)

q("q36", "multi_filter", "Máy nào bị dò mật khẩu qua SSH?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["host_name"],
          intent="topn", filters=[{"field": "service", "op": "eq",
                                   "value": "ssh"}],
          having=[{"metric_alias": "so_lan_hong", "op": "gte", "value": 20}],
          order=ORD("so_lan_hong"),
          expl="Máy bị dò mật khẩu qua dịch vụ SSH",
          chart={"type": "bar", "x": "host_name", "y": ["so_lan_hong"]}),
  rag=True)

q("q37", "multi_filter", "IP nào quét trên 50 cổng và có tỉ lệ không hồi đáp cao?",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong"),
           M("sum", "unanswered", "khong_hoi_dap")], ["source_ip"],
          intent="topn", having=[{"metric_alias": "so_cong",
                                  "op": "gte", "value": 50}],
          order=ORD("so_cong"),
          expl="IP quét trên 50 cổng, kèm số kết nối không được hồi đáp"),
  rag=True)

q("q38", "multi_filter", "Các IP đăng nhập hỏng trên máy mail",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", filters=[{"field": "host_name", "op": "eq",
                                   "value": "mail"}],
          order=ORD("so_lan_hong"),
          expl="IP có đăng nhập hỏng trên máy mail"),
  rag=True)

q("q39", "multi_filter", "Sự kiện từ nguồn sshd_auth có bao nhiêu lần thành công?",
  auth_ir([M("sum", "successes", "thanh_cong")],
          filters=[{"field": "source_system", "op": "eq",
                    "value": "sshd_auth"}],
          expl="Số lần đăng nhập thành công từ nguồn sshd_auth",
          chart={"type": "bar", "x": "thanh_cong", "y": ["thanh_cong"]}))

q("q40", "multi_filter", "IP nào vừa có sự kiện web vừa có sự kiện đăng nhập?",
  sess_ir([M("sum", "events_web", "su_kien_web"),
           M("sum", "events_auth", "su_kien_dang_nhap")], ["source_ip"],
          intent="topn",
          having=[{"metric_alias": "su_kien_web", "op": "gt", "value": 0},
                  {"metric_alias": "su_kien_dang_nhap", "op": "gt", "value": 0}],
          order=ORD("su_kien_web"),
          expl="IP có cả hoạt động web lẫn hoạt động đăng nhập — dấu hiệu "
               "tấn công nhiều giai đoạn"),
  rag=True)

q("q41", "multi_filter", "Máy chủ nào có trên 5 tài khoản khác nhau bị thử?",
  auth_ir([M("max", "distinct_users", "so_tai_khoan")], ["host_name"],
          intent="topn", having=[{"metric_alias": "so_tai_khoan",
                                  "op": "gt", "value": 5}],
          order=ORD("so_tai_khoan"),
          expl="Máy chủ bị thử trên 5 tài khoản khác nhau — dấu hiệu rải mật khẩu",
          chart={"type": "bar", "x": "host_name", "y": ["so_tai_khoan"]}))

q("q42", "multi_filter", "IP nào có ít nhất 100 request nhưng gửi dưới 500 byte?",
  scan_ir([M("sum", "event_count", "so_request"),
           M("avg", "avg_src_bytes", "byte_trung_binh")], ["source_ip"],
          intent="topn", having=[{"metric_alias": "so_request",
                                  "op": "gte", "value": 100}],
          order=ORD("so_request"),
          expl="IP có nhiều request nhưng gói tin rất nhỏ"))

# ══════════════════════════════════════════════════════════════════════
# 5. BIẾN THỂ KHOẢNG THỜI GIAN (8 câu)
# ══════════════════════════════════════════════════════════════════════

q("q43", "time_variant", "Đăng nhập hỏng trong 1 giờ qua",
  auth_ir([M("sum", "failures", "so_lan_hong")], last="1h",
          expl="Số lần đăng nhập hỏng trong 1 giờ qua",
          chart={"type": "bar", "x": "so_lan_hong", "y": ["so_lan_hong"]}))

q("q44", "time_variant", "Đăng nhập hỏng trong 15 phút gần đây",
  auth_ir([M("sum", "failures", "so_lan_hong")], last="15m",
          expl="Số lần đăng nhập hỏng trong 15 phút qua",
          chart={"type": "bar", "x": "so_lan_hong", "y": ["so_lan_hong"]}))

q("q45", "time_variant", "Thống kê đăng nhập trong 3 ngày qua",
  auth_ir([M("sum", "attempts", "so_lan_thu"),
           M("sum", "failures", "so_lan_hong")], last="3d",
          expl="Thống kê đăng nhập trong 3 ngày qua",
          chart={"type": "bar", "x": "so_lan_thu", "y": ["so_lan_thu"]}))

q("q46", "time_variant", "Sự kiện trong 30 ngày qua theo từng ngày",
  sess_ir([M("sum", "events_total", "so_su_kien")], intent="timeseries",
          bucket="1d", last="30d", expl="Sự kiện theo ngày trong 30 ngày qua",
          chart={"type": "line", "x": "ts", "y": ["so_su_kien"]}))

q("q47", "time_variant", "Đêm qua có IP nào đăng nhập hỏng nhiều không?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", last="12h", order=ORD("so_lan_hong"),
          expl="IP có đăng nhập hỏng trong 12 giờ qua"),
  rag=True)

q("q48", "time_variant", "Tuần này có bao nhiêu lần quét cổng?",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong")], last="7d",
          expl="Tổng số cổng bị chạm tới trong 7 ngày qua",
          chart={"type": "bar", "x": "so_cong", "y": ["so_cong"]}))

q("q49", "time_variant", "Hai giờ vừa rồi có gì bất thường về đăng nhập không?",
  auth_ir([M("sum", "failures", "so_lan_hong"),
           M("sum", "successes", "so_lan_thanh_cong")], ["source_ip"],
          intent="topn", last="2h", order=ORD("so_lan_hong"),
          expl="Đăng nhập hỏng và thành công theo IP trong 2 giờ qua"))

q("q50", "time_variant", "So sánh sự kiện web và mạng trong 6 giờ qua",
  sess_ir([M("sum", "events_web", "su_kien_web"),
           M("sum", "events_network", "su_kien_mang")], last="6h",
          expl="So sánh sự kiện web và mạng trong 6 giờ qua",
          chart={"type": "bar", "x": "su_kien_web", "y": ["su_kien_web", "su_kien_mang"]}))

# ══════════════════════════════════════════════════════════════════════
# 6. TIẾNG VIỆT TỰ NHIÊN / KHẨU NGỮ (10 câu)
# ══════════════════════════════════════════════════════════════════════
# Đây là nhóm quan trọng nhất về mặt đề tài: hệ thống phục vụ tiếng Việt.
# Câu ở đây viết theo cách chuyên viên NÓI, không phải cách viết tài liệu.

q("q51", "vietnamese", "Cho tôi xem thằng IP nào phá nhiều nhất đêm qua",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", last="12h", order=ORD("so_lan_hong"), limit=10,
          expl="IP có nhiều lần đăng nhập hỏng nhất trong 12 giờ qua"),
  rag=True)

q("q52", "vietnamese", "Có ai cố đăng nhập vào máy chủ mail không?",
  auth_ir([M("sum", "attempts", "so_lan_thu"),
           M("sum", "failures", "so_lan_hong")], ["source_ip"],
          intent="topn", filters=[{"field": "host_name", "op": "eq",
                                   "value": "mail"}],
          order=ORD("so_lan_thu"),
          expl="Các IP có thử đăng nhập vào máy mail"))

q("q53", "vietnamese", "Máy nào đang bị dò mật khẩu vậy?",
  auth_ir([M("sum", "failures", "so_lan_hong")], ["host_name"],
          intent="topn",
          having=[{"metric_alias": "so_lan_hong", "op": "gte", "value": 20}],
          order=ORD("so_lan_hong"),
          expl="Máy chủ có nhiều lần đăng nhập hỏng — dấu hiệu bị dò mật khẩu",
          chart={"type": "bar", "x": "host_name", "y": ["so_lan_hong"]}),
  rag=True)

q("q54", "vietnamese", "Thống kê giúp tôi số lần login fail theo tiếng",
  auth_ir([M("sum", "failures", "so_lan_hong")], intent="timeseries",
          bucket="1h", expl="Số lần đăng nhập hỏng theo từng giờ",
          chart={"type": "line", "x": "ts", "y": ["so_lan_hong"]}))

q("q55", "vietnamese", "Ai vào được hệ thống sau khi thử sai nhiều lần?",
  auth_ir([M("sum", "failures", "so_lan_hong"),
           M("sum", "successes", "so_lan_thanh_cong")],
          ["source_ip", "host_name"], intent="topn",
          having=[{"metric_alias": "so_lan_hong", "op": "gte", "value": 10},
                  {"metric_alias": "so_lan_thanh_cong", "op": "gt", "value": 0}],
          order=ORD("so_lan_hong"),
          expl="IP đăng nhập thành công sau một chuỗi thất bại"),
  rag=True)

q("q56", "vietnamese", "Có con nào quét cổng lung tung không?",
  scan_ir([M("sum", "distinct_dst_ports", "so_cong")], ["source_ip"],
          intent="topn",
          having=[{"metric_alias": "so_cong", "op": "gte", "value": 50}],
          order=ORD("so_cong"),
          expl="IP chạm tới từ 50 cổng khác nhau trở lên"))

q("q57", "vietnamese", "Xem thử traffic web mấy hôm nay thế nào",
  sess_ir([M("sum", "events_web", "su_kien_web")], intent="timeseries",
          bucket="1d", last="7d", expl="Sự kiện web theo ngày trong 7 ngày qua",
          chart={"type": "line", "x": "ts", "y": ["su_kien_web"]}))

q("q58", "vietnamese", "Thằng 203.0.113.45 nó làm gì trên hệ thống?",
  sess_ir([M("sum", "events_web", "su_kien_web"),
           M("sum", "events_auth", "su_kien_dang_nhap"),
           M("sum", "auth_failures", "dang_nhap_hong")], ["host_name"],
          intent="topn",
          filters=[{"field": "source_ip", "op": "eq",
                    "value": "203.0.113.45"}],
          order=ORD("su_kien_dang_nhap"),
          expl="Hoạt động của IP 203.0.113.45 theo từng máy đích",
          chart={"type": "bar", "x": "host_name",
                 "y": ["su_kien_dang_nhap"]}),
  rag=True)

q("q59", "vietnamese", "Tài khoản nào bị nhắm tới nhiều nhất?",
  auth_ir([M("max", "distinct_users", "so_tai_khoan"),
           M("sum", "failures", "so_lan_hong")], ["host_name"],
          intent="topn", order=ORD("so_lan_hong"),
          expl="Máy chủ và số tài khoản khác nhau bị nhắm tới",
          chart={"type": "bar", "x": "host_name", "y": ["so_lan_hong"]}))

q("q60", "vietnamese", "Tình hình an ninh 24h qua ra sao?",
  sess_ir([M("sum", "events_total", "tong_su_kien"),
           M("sum", "auth_failures", "dang_nhap_hong"),
           M("sum", "auth_successes", "dang_nhap_thanh_cong")],
          ["source_ip"], intent="topn", order=ORD("dang_nhap_hong"), limit=20,
          expl="Tổng quan hoạt động theo IP nguồn trong 24 giờ qua"),
  rag=True)


# ══════════════════════════════════════════════════════════════════════

def main() -> int:
    cat = get_catalog()
    bad = 0
    seen: set[str] = set()

    for item in Q:
        if item["id"] in seen:
            print(f" [X] {item['id']}: trùng mã")
            bad += 1
        seen.add(item["id"])
        try:
            # Kiểm phiếu đáp án bằng CHÍNH bộ kiểm duyệt lớp 1 mà tác tử phải
            # qua. Đáp án không qua nổi lớp 1 thì đáp án sai, không phải tác tử
            # sai — và đó là loại lỗi làm hỏng cả bảng số liệu báo cáo.
            ir = QueryIR.model_validate(item["ir"])
            from app.query.guardrail import validate_ir
            rep = validate_ir(ir, cat)
            if not rep.passed:
                print(f" [X] {item['id']}: {rep.repair_message()[:150]}")
                bad += 1
        except Exception as e:  # noqa: BLE001
            print(f" [X] {item['id']}: {type(e).__name__}: {str(e)[:200]}")
            bad += 1

    n_rag = sum(1 for i in Q if i["rag_example"])
    print(f"\n {len(Q)} câu hỏi, {n_rag} làm ví dụ mẫu, "
          f"{len(Q) - n_rag} giữ kín")
    by_cat: dict[str, int] = {}
    for i in Q:
        by_cat[i["category"]] = by_cat.get(i["category"], 0) + 1
    for k, v in sorted(by_cat.items()):
        print(f"   {k:14} {v}")

    if bad:
        print(f"\n {bad} phiếu đáp án KHÔNG hợp lệ — sửa trước khi dùng.")
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for i in Q:
            f.write(json.dumps(i, ensure_ascii=False) + "\n")
    print(f"\n [v] đã ghi {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
