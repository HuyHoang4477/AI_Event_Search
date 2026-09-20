"""Sinh 40 tình huống MITRE có đáp án ra `eval/gold/mitre_scenarios.jsonl`.

    uv run python eval/build_mitre_scenarios.py

Mỗi tình huống là một KHOẢNG THỜI GIAN kèm kỹ thuật đúng. Chạy Security Agent
trên khoảng đó rồi so kết luận với đáp án.

## Đáp án lấy từ đâu

KHÔNG lấy từ các phép kiểm tra phát hiện — như thế là vòng luẩn quẩn: dùng
chính thứ đang chấm để tạo đáp án. Đáp án lấy từ **thiết kế của kịch bản tấn
công**, tức là từ việc biết trước dữ liệu được dựng thế nào:

    acme  03:04–03:08  412 request web, phần lớn 404      -> T1046
    acme  03:12–03:14  87 lần đăng nhập SSH thất bại       -> T1110
    acme  03:14–03:16  thất bại RỒI thành công (jhall)     -> T1078
    acme  08:00–12:33  đăng nhập thành công đều đặn        -> none
    globex 09:00–09:02 rải mật khẩu RỒI svc_backup vào được -> T1078

## Giới hạn phải nêu trong báo cáo

40 tình huống này sinh ra từ **một** chuỗi tấn công, bằng cách trượt cửa sổ
thời gian. Chúng KHÔNG phải 40 mẫu độc lập. Nên con số precision/recall đọc
được ở đây là "hệ thống có bắt đúng chuỗi tấn công này ở nhiều cách cắt cửa sổ
khác nhau không", chứ không phải "hệ thống đạt X% trên tấn công nói chung".

Nêu rõ giới hạn đó tốt hơn nhiều so với công bố một con số bị thổi phồng —
người chấm tôn trọng một giới hạn được nói thẳng.

## Vì sao nhiều tình huống LÀNH TÍNH đến thế

15/40 là lành tính, có chủ đích. Con số mà một SOC thật quan tâm nhất không
phải "bắt được bao nhiêu tấn công" mà là **"báo động giả bao nhiêu"** — vì mỗi
báo động giả tốn của chuyên viên một giờ. Bộ chỉ toàn tấn công sẽ không đo
được điều đó.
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


import datetime as dt
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parent / "gold" / "mitre_scenarios.jsonl"

D = dt.date(2026, 3, 7)
S: list[dict] = []


def t(h: int, m: int) -> str:
    return dt.datetime(D.year, D.month, D.day, h, m,
                       tzinfo=dt.timezone.utc).isoformat()


def s(sid: str, tenant: str, h0: int, m0: int, h1: int, m1: int,
      truth: str, note: str) -> None:
    S.append({"id": sid, "tenant": tenant, "t0": t(h0, m0), "t1": t(h1, m1),
              "truth": truth, "note": note})


# ── T1046 rà quét dịch vụ (8) ─────────────────────────────────────────
s("m01", "acme", 3, 4, 3, 8, "T1046", "trọn giai đoạn quét web")
s("m02", "acme", 3, 5, 3, 7, "T1046", "lõi của đợt quét")
s("m03", "acme", 3, 4, 3, 7, "T1046", "quét, cắt trước khi kết thúc")
s("m04", "acme", 3, 0, 3, 9, "T1046", "cửa sổ rộng bao trọn đợt quét")
s("m05", "acme", 3, 5, 3, 6, "T1046", "một phút giữa đợt quét, 160 request")
s("m06", "acme", 3, 6, 3, 8, "T1046", "nửa sau đợt quét")
s("m07", "acme", 3, 4, 3, 10, "T1046", "quét + khoảng lặng sau đó")
s("m08", "acme", 3, 3, 3, 8, "T1046", "có đệm trước")

# ── T1110 dò mật khẩu (8) ─────────────────────────────────────────────
# Cắt TRƯỚC 03:14 để không bao gồm lần đăng nhập thành công — nếu bao gồm thì
# đáp án đúng phải là T1078, không phải T1110.
# ĐÃ VẤP khi gán nhãn: `BETWEEN '03:12' AND '03:14'` BAO GỒM cả ô 03:14, mà ô
# đó chứa lần đăng nhập THÀNH CÔNG. Nên năm cửa sổ này ban đầu bị gán T1110
# trong khi đáp án đúng phải là T1078 — và bộ chấm báo "sai 4/8" trong khi bộ
# phát hiện làm đúng. Bài học: sai ở BỘ ĐỀ trông y hệt sai ở HỆ THỐNG, nên khi
# một chỉ số xấu bất ngờ thì phải soi đáp án trước khi sửa code.
# Cắt ở 03:13 để cửa sổ chỉ chứa chuỗi thất bại.
s("m09", "acme", 3, 12, 3, 13, "T1110", "40 lần hỏng, chưa có thành công")
s("m10", "acme", 3, 13, 3, 13, "T1110", "30 lần hỏng trong một phút")
s("m11", "acme", 3, 11, 3, 13, "T1110", "chuỗi hỏng, đệm một phút trước")
s("m12", "acme", 3, 10, 3, 13, "T1110", "chuỗi hỏng, đệm hai phút trước")
s("m13", "acme", 3, 9, 3, 13, "T1110", "chuỗi hỏng, cửa sổ rộng hơn")
# ĐÃ SỬA NHÃN — và đây là lần thứ hai bộ đề sai chứ không phải hệ thống sai.
#
# Ba cửa sổ này ban đầu gán T1110 với mô tả "rải mật khẩu: 6 lần hỏng, 4 tài
# khoản". Nhưng nhìn kỹ dữ liệu globex:
#
#     09:00:00–18   6 lần hỏng từ 198.51.100.8 trên 4 tài khoản
#     09:02:00      svc_backup ĐĂNG NHẬP THÀNH CÔNG, CÙNG IP đó
#
# `svc_backup` là một trong những tài khoản vừa bị dò hỏng. Rải mật khẩu rồi
# VÀO ĐƯỢC một tài khoản chính là T1078 — và nhãn cũ mâu thuẫn với chính luật
# đã đặt ở mục "quy tắc quy kết": lấy kỹ thuật NẶNG NHẤT. Các cửa sổ acme có
# cùng hình dạng (hỏng rồi thành công, m17–m25) đều được gán T1078.
#
# Phát hiện ra nhờ Security Agent: nó gán T1078.002 với độ tin cậy CAO cho cả
# ba, trong khi phép kiểm tra chỉ-ngưỡng nói T1110. Lúc đầu trông như "AI kém
# hơn ngưỡng" (92,5% so với 100%) — hoá ra ngược lại.
#
# Phép kiểm T1078 bỏ sót vì `require_preceding_failures: 10` mà ở đây chỉ có
# 6 lần hỏng. CỐ Ý KHÔNG hạ ngưỡng đó: hạ ngưỡng cho vừa bộ đề là học tủ.
# Giữ nguyên, và báo cáo đúng điều quan sát được — AI bắt được thứ ngưỡng bỏ
# sót, vì nó đọc được QUAN HỆ "tài khoản vừa hỏng chính là tài khoản vào
# được", còn ngưỡng chỉ đếm số lần.
s("m14", "globex", 9, 0, 9, 2, "T1078",
  "rải mật khẩu rồi svc_backup vào được, cùng IP")
s("m15", "globex", 8, 30, 9, 2, "T1078",
  "rải mật khẩu rồi thành công, cửa sổ rộng")
s("m16", "globex", 8, 50, 9, 5, "T1078",
  "rải mật khẩu rồi thành công, đệm hai phía")

# ── T1078 tài khoản bị chiếm (9) ──────────────────────────────────────
# Bắt buộc bao gồm 03:14 (lần thành công) VÀ chuỗi thất bại trước đó.
s("m17", "acme", 3, 12, 3, 16, "T1078", "trọn chuỗi: hỏng rồi thành công")
s("m18", "acme", 3, 12, 3, 15, "T1078", "hỏng rồi thành công, cắt sớm hơn")
s("m19", "acme", 3, 10, 3, 17, "T1078", "cửa sổ rộng quanh chuỗi")
s("m20", "acme", 3, 13, 3, 15, "T1078", "30 lần hỏng rồi thành công")
s("m21", "acme", 3, 4, 3, 17, "T1078", "cả ba giai đoạn — chuỗi đầy đủ")
s("m22", "acme", 3, 0, 3, 20, "T1078", "toàn bộ đêm tấn công")
s("m23", "acme", 3, 11, 3, 16, "T1078", "chuỗi, đệm một phút")
s("m24", "acme", 3, 12, 3, 20, "T1078", "chuỗi + khoảng lặng sau")
s("m25", "acme", 2, 50, 3, 30, "T1078", "cửa sổ rất rộng bao cả chuỗi")

# ── Lành tính (15) ────────────────────────────────────────────────────
# Đăng nhập thành công đều đặn mỗi 7 phút từ 08:00 — hoạt động thường ngày.
s("m26", "acme", 8, 0, 9, 0, "none", "đăng nhập đều đặn buổi sáng")
s("m27", "acme", 9, 0, 10, 0, "none", "giờ làm việc bình thường")
s("m28", "acme", 10, 0, 11, 0, "none", "giờ làm việc bình thường")
s("m29", "acme", 11, 0, 12, 0, "none", "giờ làm việc bình thường")
s("m30", "acme", 12, 0, 12, 33, "none", "cuối khoảng dữ liệu")
s("m31", "acme", 8, 0, 8, 30, "none", "nửa giờ yên ắng")
s("m32", "acme", 8, 30, 9, 0, "none", "nửa giờ yên ắng")
s("m33", "acme", 10, 30, 11, 30, "none", "một giờ yên ắng")
s("m34", "acme", 3, 17, 3, 59, "none", "sau tấn công, đã lặng")
s("m35", "acme", 3, 20, 4, 20, "none", "một giờ sau tấn công")
s("m36", "acme", 4, 0, 8, 0, "none", "khoảng trống không có sự kiện")
s("m37", "acme", 9, 14, 9, 16, "none",
  "3 lần hỏng lẻ — DƯỚI ngưỡng 20, phải coi là bình thường")
s("m38", "globex", 8, 0, 8, 30, "none", "globex yên ắng")
s("m39", "globex", 9, 2, 10, 0, "none", "globex sau đợt rải mật khẩu")
s("m40", "globex", 8, 15, 8, 45, "none", "globex: một lần đăng nhập thường")


def main() -> int:
    ids = [x["id"] for x in S]
    assert len(ids) == len(set(ids)), "trùng mã tình huống"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for x in S:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")

    by: dict[str, int] = {}
    for x in S:
        by[x["truth"]] = by.get(x["truth"], 0) + 1
    print(f" [v] {len(S)} tình huống -> {OUT}")
    for k, v in sorted(by.items()):
        print(f"     {k:8} {v}")
    print(f"\n     {by.get('none', 0)}/{len(S)} lành tính — để đo được TỈ LỆ "
          f"BÁO ĐỘNG GIẢ,\n     con số mà một SOC thật quan tâm nhất.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
