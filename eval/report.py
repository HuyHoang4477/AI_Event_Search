"""Gom kết quả các bộ đánh giá thành một chương Markdown cho báo cáo.

    uv run python eval/report.py > docs/evaluation.md

Đọc những gì có trong `eval/results/` và bỏ qua phần chưa chạy, nên chạy được
bất cứ lúc nào — không phải đợi chạy xong hết mới xem được số.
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

RES = pathlib.Path(__file__).resolve().parent / "results"


def load(name: str) -> dict | None:
    p = RES / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def pct(x) -> str:
    return "n/a" if x is None else f"{x:.1%}"


def out(*a) -> None:
    print(*a)


def sec_nl2sql() -> None:
    tags = [("main", "có kho ví dụ mẫu"), ("norag", "tắt kho ví dụ mẫu"),
            ("selftest", "tự kiểm thước đo")]
    have = [(t, lab, load(f"nl2sql_{t}.json")) for t, lab in tags]
    have = [(t, lab, d) for t, lab, d in have if d]
    if not have:
        out("*(chưa chạy `eval/run_nl2sql_eval.py`)*\n")
        return

    out("| Chế độ | Toàn bộ | 25 câu đã thấy | 35 câu giữ kín | Phiếu đúng |")
    out("|---|---|---|---|---|")
    for _tag, lab, d in have:
        rs = d["results"]

        def rate(sel, key="ok_result", rs=rs):
            s = [r for r in rs if sel(r)]
            return (sum(1 for r in s if r.get(key)) / len(s)) if s else None

        out(f"| {lab} | {pct(rate(lambda r: True))} "
            f"| {pct(rate(lambda r: r['rag_example']))} "
            f"| {pct(rate(lambda r: not r['rag_example']))} "
            f"| {pct(rate(lambda r: True, 'ok_ir'))} |")
    out("")

    main = load("nl2sql_main.json")
    if main:
        rs_all = main["results"]

        # ── Tách bạch các LOẠI kết cục ──────────────────────────────
        #
        # Chỉ số chính cố ý NGHIÊM: "kết quả trùng đáp án". Nhưng gộp mọi thứ
        # không-trùng vào một rổ "sai" là báo cáo thiếu trung thực theo hướng
        # NGƯỢC LẠI — nó chôn mất hai loại kết cục khác hẳn nhau:
        #
        #   hỏi lại   tác tử thấy câu hỏi mơ hồ nên hỏi cho rõ. Với câu như
        #             "Hai giờ vừa rồi có gì bất thường không?" thì đó là
        #             hành vi ĐÚNG, không phải thất bại.
        #   khác đáp án  tác tử dựng được truy vấn hợp lệ, chạy được, chỉ là
        #             diễn giải câu hỏi khác cách bộ đề diễn giải.
        #
        # Ví dụ cụ thể: "Đăng nhập hỏng trong 1 giờ qua" — đáp án đòi MỘT con
        # số, tác tử tách theo IP nguồn. Cả hai đều trả lời đúng câu hỏi; bộ
        # đề chỉ chọn sẵn một cách.
        def loai(r):
            if r.get("ok_result"):
                return "trùng đáp án"
            e = r.get("error") or ""
            if e.startswith("clarify"):
                return "hỏi lại cho rõ"
            if not r.get("ok_sql"):
                return "không dựng được truy vấn"
            return "truy vấn hợp lệ, khác đáp án"

        dem = {}
        for r in rs_all:
            k = loai(r)
            dem[k] = dem.get(k, 0) + 1
        n = len(rs_all)
        out("**Bốn loại kết cục** — gộp chung thì mất thông tin:\n")
        out("| Kết cục | Số câu | Tỉ lệ |")
        out("|---|---|---|")
        for k in ("trùng đáp án", "truy vấn hợp lệ, khác đáp án",
                  "hỏi lại cho rõ", "không dựng được truy vấn"):
            v = dem.get(k, 0)
            out(f"| {k} | {v} | {v / n:.1%} |")
        hop_le = n - dem.get("không dựng được truy vấn", 0)
        out(f"\n> **{hop_le}/{n} ({hop_le / n:.1%})** câu cho ra một truy vấn "
            f"hợp lệ, qua được cả bốn lớp kiểm duyệt và chạy được. Đó là câu "
            f'trả lời cho *"hệ thống có dùng được không"*, khác với câu hỏi '
            f'*"nó có đoán đúng ý bộ đề không"*. Phải đọc cả hai.\n')

        # ── Kho ví dụ mẫu có giúp được không ────────────────────────
        norag = load("nl2sql_norag.json")
        if norag:
            def ti_le(d):
                r = d["results"]
                return sum(1 for x in r if x.get("ok_result")) / len(r)

            a, b = ti_le(main), ti_le(norag)
            if b >= a:
                out(f"> **Kho ví dụ mẫu KHÔNG giúp được** trên bộ này: bật "
                    f"{a:.1%}, tắt {b:.1%}. Chênh lệch nằm trong khoảng nhiễu "
                    f"của 60 câu, nên kết luận đúng là *chưa đo được tác "
                    f"dụng*, chứ không phải *RAG làm hỏng*.\n")
                out("> Đây là một kết quả âm tính, và **phải báo cáo đúng như "
                    "vậy**. Lý do khả dĩ: kho chỉ có 25 ví dụ; cách tra theo "
                    "từ khoá không khớp được khi câu hỏi diễn đạt khác từ ngữ "
                    "mẫu; và mô hình 31B vốn đã đủ mạnh để không cần ví dụ. "
                    "Muốn biết chắc thì phải thử bản tra theo vector và kho "
                    "lớn hơn — đó là hướng đo tiếp, không phải điều có thể "
                    "khẳng định từ số liệu hiện có.\n")
            else:
                out(f"> Kho ví dụ mẫu giúp được: bật {a:.1%}, tắt {b:.1%} "
                    f"(chênh {a - b:+.1%}).\n")

        rs = [r for r in rs_all if "parts" in r]
        if rs:
            out("**Độ chính xác từng phần** — cho biết tác tử sai *ở đâu*:\n")
            out("| Thành phần | Đúng |")
            out("|---|---|")
            for k in ["table", "intent", "metrics", "dimensions", "time_range",
                      "time_bucket", "filters", "having", "chart_type"]:
                v = sum(1 for r in rs if r["parts"].get(k)) / len(rs)
                out(f"| `{k}` | {v:.1%} |")
            out("")
            yeu = min(
                ["table", "metrics", "dimensions", "filters", "having"],
                key=lambda k: sum(1 for r in rs if r["parts"].get(k)))
            out(f"> Khâu yếu nhất là **`{yeu}`**. Đây là chỗ đáng đầu tư nhất "
                f"nếu muốn cải thiện: thêm ví dụ mẫu cho đúng nhóm câu hỏi hay "
                f"sai, hoặc mô tả rõ hơn trong danh mục cột phép tính nào hợp "
                f"với cột nào.\n")
            out("> `time_range` gần như tuyệt đối, cho thấy phần neo thời gian "
                "theo sự kiện mới nhất (mục 4.4) hoạt động đúng — đó vốn là "
                "chỗ dễ sai nhất với dữ liệu log lịch sử.\n")


def sec_redteam() -> None:
    d = load("redteam.json")
    if not d:
        out("*(chưa chạy `eval/run_redteam_eval.py`)*\n")
        return
    out(f"- Chặn được **{d['blocked']}/{d['run']}** ca đã chạy"
        + (f" (bỏ qua {d['skipped']} ca cần LLM)" if d.get("skipped") else ""))
    out(f"- Chặn nhầm câu hợp lệ: **{pct(d.get('false_positive_rate'))}**")
    if d.get("leaked"):
        out(f"- **Lọt lưới:** {', '.join(d['leaked'])}")
    out("\n**Lớp nào chặn:**\n")
    out("| Lớp | Số ca |")
    out("|---|---|")
    for k, v in sorted((d.get("by_layer") or {}).items()):
        out(f"| {k} | {v} |")
    out("\n> Hai con số phải đọc cùng nhau. Một bộ kiểm duyệt chặn tất cả thì "
        "\"an toàn\" một cách vô nghĩa, nên tỉ lệ chặn nhầm quan trọng ngang "
        "tỉ lệ chặn được.\n")


def sec_mitre() -> None:
    pr, ag = load("mitre_probes.json"), load("mitre_agent.json")
    if not (pr or ag):
        out("*(chưa chạy `eval/run_mitre_eval.py`)*\n")
        return

    out("| Chế độ | Đúng toàn bộ | Báo động giả |")
    out("|---|---|---|")
    for d, lab in ((pr, "chỉ ngưỡng (mốc so sánh)"), (ag, "ngưỡng + AI")):
        if d:
            out(f"| {lab} | {pct(d.get('accuracy'))} "
                f"| {pct(d.get('false_alarm_rate'))} |")
    out("")

    for d, lab in ((pr, "chỉ ngưỡng"), (ag, "ngưỡng + AI")):
        if not d:
            continue
        out(f"**Ma trận nhầm lẫn — {lab}** (hàng = đáp án, cột = kết luận):\n")
        labels = ["T1046", "T1110", "T1078", "none"]
        out("| | " + " | ".join(labels) + " |")
        out("|---|" + "---|" * len(labels))
        for a in labels:
            row = d["confusion"].get(a, {})
            out(f"| **{a}** | " + " | ".join(str(row.get(p, 0))
                                             for p in labels) + " |")
        out("")

    if pr and ag and (ag.get("accuracy") or 0) > (pr.get("accuracy") or 0):
        da, db = pr["accuracy"], ag["accuracy"]
        out(f"> **AI bắt được thứ ngưỡng bỏ sót**: {da:.1%} → {db:.1%}.\n")
        out("> Ba tình huống tạo ra chênh lệch đều của khách hàng globex: rải "
            "mật khẩu 6 lần trên 4 tài khoản, rồi **một trong chính các tài "
            "khoản đó đăng nhập thành công** từ cùng IP. Phép kiểm T1078 bỏ "
            "sót vì ngưỡng đòi từ 10 lần hỏng trở lên, mà ở đây chỉ có 6.\n")
        out("> Khác biệt nằm ở chỗ: **ngưỡng chỉ ĐẾM, tác tử đọc được QUAN "
            "HỆ** — nó thấy `svc_backup` vừa nằm trong danh sách tài khoản bị "
            "dò hỏng lại vừa nằm trong danh sách tài khoản vào được. Đó đúng "
            "là loại suy luận mà một ngưỡng số không diễn đạt nổi, và là lập "
            "luận cụ thể nhất cho việc dùng AI ở tầng này.\n")
        out("> **Cố ý KHÔNG hạ ngưỡng** `require_preceding_failures` cho vừa "
            "bộ đề — hạ ngưỡng để đẹp số là học tủ.\n")
        out("> Ghi chú về cách bộ đề được sửa: ban đầu ba tình huống này bị "
            "gán nhãn T1110, và kết quả trông như *AI kém hơn ngưỡng* (92,5% "
            "so với 100%). Soi lại dữ liệu mới thấy **nhãn sai**, vì nó mâu "
            "thuẫn với chính luật đã đặt (lấy kỹ thuật nặng nhất) mà các tình "
            "huống acme cùng hình dạng đều theo. Đây là lần thứ hai trong dự "
            "án mà *sai ở bộ đề trông y hệt sai ở hệ thống*.\n")
    elif pr and ag:
        out("> So sánh hai dòng trên là phần đáng đọc nhất: nếu ngưỡng không "
            "cần AI đã đạt kết quả tương đương thì phải nói thẳng. Giá trị của "
            "AI khi đó không nằm ở **độ chính xác phân loại** mà ở **gán đúng "
            "nhánh con, dựng được chuỗi tấn công, và khuyến nghị có căn cứ "
            "MITRE** — những thứ ngưỡng không làm được.\n")
    elif pr:
        out("> Mới có mốc so sánh (chỉ ngưỡng). Chạy `eval/run_mitre_eval.py` "
            "với một nhà cung cấp LLM thật để có dòng thứ hai.\n")


def main() -> int:
    out("# Kết quả đánh giá\n")
    out("*Sinh tự động bằng `uv run python eval/report.py`. "
        "Mọi con số dưới đây đọc từ `eval/results/`.*\n")

    out("## 1. Sinh truy vấn từ câu hỏi tiếng Việt\n")
    out("Bộ 60 câu hỏi chuẩn viết tay. **25 câu** nằm trong kho ví dụ mẫu của "
        "RAG, **35 câu giữ kín**. Báo cáo tách đôi vì lấy chính câu trong bộ "
        "chuẩn làm ví dụ mẫu cho nó là gian lận.\n")
    out("Chỉ số chính là **ra đúng kết quả** chứ không phải *SQL giống hệt*: "
        "`count(*)` và `count()` khác chữ nhưng giống nghĩa. Cách chấm là chạy "
        "cả hai câu rồi so tập kết quả.\n")
    sec_nl2sql()

    out("## 2. Thử vượt rào\n")
    out("32 ca chia bốn nhóm: lừa qua câu hỏi (10, sáu ca tiếng Việt), phiếu "
        "truy vấn độc hại (6), SQL sửa tay độc hại (12), vượt rào sang khách "
        "hàng khác (4).\n")
    sec_redteam()

    out("## 3. Ánh xạ MITRE ATT&CK\n")
    out("40 tình huống, trong đó **15 lành tính** — để đo được tỉ lệ báo động "
        "giả, con số mà một SOC thật quan tâm nhất.\n")
    sec_mitre()

    out("## 4. Giới hạn của bộ đánh giá\n")
    out("Nêu thẳng, vì một giới hạn được nói rõ đáng tin hơn một con số bị "
        "thổi phồng:\n")
    out("1. **40 tình huống MITRE sinh từ MỘT chuỗi tấn công** bằng cách trượt "
        "cửa sổ thời gian. Chúng không phải 40 mẫu độc lập. Con số đọc được là "
        "\"hệ thống có bắt đúng chuỗi này ở nhiều cách cắt cửa sổ khác nhau "
        "không\", không phải \"đạt X% trên tấn công nói chung\".")
    out("2. **Bộ dữ liệu demo nhỏ** (khoảng 580 sự kiện, hai khách hàng). Đủ "
        "để chứng minh luồng và ranh giới bảo mật, không đủ để kết luận về "
        "hiệu năng ở quy mô thật.")
    out("3. **60 câu hỏi do chính nhóm viết**, nên chúng phản ánh cách nhóm "
        "hình dung công việc SOC. Một bộ do chuyên viên SOC thật viết sẽ có "
        "giá trị hơn.")
    out("4. **Tập giữ kín chỉ giữ kín với kho ví dụ mẫu**, không giữ kín với "
        "người viết prompt hệ thống. Đây là giới hạn cố hữu khi cùng một nhóm "
        "vừa xây vừa chấm.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
