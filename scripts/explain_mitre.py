
#!/usr/bin/env python
"""Giải thích cấu trúc MITRE ATT&CK và cách hệ thống dùng từng mảnh.

    uv run python scripts/explain_mitre.py

Đọc từ dữ liệu THẬT đã tải về, không phải mô tả lý thuyết.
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
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

REPO = pathlib.Path(__file__).resolve().parents[1]
FULL = REPO / "data" / "mitre" / "_enterprise-attack-full.json"
SUBSET = REPO / "data" / "mitre" / "attack_subset.json"


def rule(t: str, ch: str = "═") -> None:
    print(f"\n{ch * 78}\n  {t}\n{ch * 78}")


def extid(o: dict) -> str:
    for r in o.get("external_references", []):
        if r.get("source_name") == "mitre-attack":
            return r.get("external_id", "")
    return ""


def main() -> int:
    if not FULL.exists():
        print(f" Chưa có {FULL.relative_to(REPO)}.\n"
              f" Tải bằng lệnh trong app/rag/ingest_mitre.py")
        return 1

    bundle = json.loads(FULL.read_text(encoding="utf-8"))
    objs = bundle["objects"]
    by_id = {o.get("id"): o for o in objs}

    # ══════════════════════════════════════════════════════════════════
    rule("1. MITRE ATT&CK LÀ GÌ")
    # ══════════════════════════════════════════════════════════════════
    print("""
Một cuốn từ điển chuẩn hoá về HÀNH VI của kẻ tấn công. Ba tầng:

    CHIẾN THUẬT (tactic)   — kẻ tấn công MUỐN GÌ ở bước này
                             vd: Credential Access = chiếm được tài khoản
       └─ KỸ THUẬT (technique)  — LÀM CÁCH NÀO
                             vd: T1110 Brute Force = thử mật khẩu liên tục
            └─ NHÁNH CON (sub-technique) — cụ thể hơn nữa
                             vd: T1110.003 Password Spraying

Giá trị của nó với đề tài: thay vì báo "IP X đăng nhập hỏng 87 lần" (một sự
kiện rời rạc), ta báo "T1110 Brute Force" — một NHÃN CHUẨN QUỐC TẾ mà mọi
chuyên viên SOC đều hiểu, tra cứu được, và có sẵn biện pháp khắc phục.""")

    tactics = [o for o in objs if o.get("type") == "x-mitre-tactic"]
    techs = [o for o in objs if o.get("type") == "attack-pattern"
             and not o.get("revoked") and not o.get("x_mitre_deprecated")]
    subs = [o for o in techs if o.get("x_mitre_is_subtechnique")]
    print(f"\n  Bản hiện tại có: {len(tactics)} chiến thuật, "
          f"{len(techs) - len(subs)} kỹ thuật, {len(subs)} nhánh con")
    print(f"  Đề tài chỉ dùng 3 kỹ thuật + 8 nhánh con = 11 mã.")

    # ══════════════════════════════════════════════════════════════════
    rule("2. NÓ ĐƯỢC LƯU THẾ NÀO (định dạng STIX 2.1)")
    # ══════════════════════════════════════════════════════════════════
    print("""
KHÔNG phải một bảng phẳng. Nó là một ĐỒ THỊ: các đối tượng rời rạc, nối với
nhau bằng những đối tượng "quan hệ" riêng.

Đây là chỗ dễ hiểu nhầm nhất, và cũng là chỗ tôi đã vấp hai lần.""")

    kinds = Counter(o.get("type") for o in objs)
    print(f"\n  Tổng {len(objs):,} đối tượng, các loại chính:\n")
    labels = {
        "attack-pattern": "kỹ thuật (T####)",
        "course-of-action": "biện pháp khắc phục (M####)",
        "x-mitre-detection-strategy": "chiến lược phát hiện",
        "x-mitre-analytic": "luật phát hiện cụ thể  <-- NỘI DUNG THẬT Ở ĐÂY",
        "relationship": "quan hệ nối các đối tượng",
        "intrusion-set": "nhóm tấn công (G####)",
        "malware": "mã độc (S####)",
        "x-mitre-data-component": "thành phần dữ liệu",
    }
    for k, n in kinds.most_common(10):
        print(f"    {k:32} {n:6,}  {labels.get(k, '')}")

    # ══════════════════════════════════════════════════════════════════
    rule("3. ĐI THEO MỘT KỸ THUẬT THẬT: T1110 BRUTE FORCE")
    # ══════════════════════════════════════════════════════════════════
    t = next(o for o in techs if extid(o) == "T1110")
    sid = t["id"]

    print(f"""
Đối tượng kỹ thuật chỉ chứa MÔ TẢ. Mọi thứ khác nằm ở đối tượng riêng, nối
bằng quan hệ:

  attack-pattern  T1110 "{t.get('name')}"
       │
       ├── kill_chain_phases ──> chiến thuật: {', '.join(
        p['phase_name'] for p in t.get('kill_chain_phases', []))}
       │""")

    rels = [r for r in objs if r.get("type") == "relationship"
            and r.get("target_ref") == sid]
    rc = Counter(r.get("relationship_type") for r in rels)
    for rtype, n in rc.most_common():
        meaning = {
            "uses": "nhóm/mã độc nào đã dùng kỹ thuật này (ví dụ thực tế)",
            "mitigates": "biện pháp khắc phục  <-- NGUỒN KHUYẾN NGHỊ của ta",
            "detects": "chiến lược phát hiện  <-- NGUỒN TRI THỨC PHÁT HIỆN",
            "subtechnique-of": "nhánh con của kỹ thuật này",
        }.get(rtype, "")
        print(f"       ├── <── {n:3} quan hệ '{rtype}'   {meaning}")

    print(f"\n  Các nhánh con của T1110:")
    for r in rels:
        if r.get("relationship_type") == "subtechnique-of":
            child = by_id.get(r["source_ref"], {})
            print(f"       └── {extid(child):12} {child.get('name')}")

    # ══════════════════════════════════════════════════════════════════
    rule("4. CÁI BẪY: NỘI DUNG PHÁT HIỆN NẰM SÂU HAI TẦNG")
    # ══════════════════════════════════════════════════════════════════
    print(f"""
Trường `x_mitre_detection` KHÔNG CÒN TỒN TẠI trong bản hiện hành:

    T1110 có x_mitre_detection? {bool(t.get('x_mitre_detection'))}

Mô tả của chính quan hệ `detects` cũng RỖNG. Nội dung thật nằm ở:

    T1110 ──detects──> x-mitre-detection-strategy
                              │
                              └─ x_mitre_analytic_refs ──> x-mitre-analytic
                                                                  │
                                                            NỘI DUNG Ở ĐÂY

Đọc một tầng thì ra 0 đoạn phát hiện. Tôi đã vấp đúng chỗ này.""")

    det = [r for r in rels if r.get("relationship_type") == "detects"]
    if det:
        strat = by_id.get(det[0]["source_ref"], {})
        refs = strat.get("x_mitre_analytic_refs", [])
        print(f"\n  Chiến lược: \"{strat.get('name')}\"")
        print(f"  Số luật phát hiện bên trong: {len(refs)}\n")
        for ref in refs[:2]:
            a = by_id.get(ref, {})
            print(f"    ┌─ {a.get('name')} "
                  f"({', '.join(a.get('x_mitre_platforms', []))})")
            print(f"    │  {a.get('description', '')[:110]}")
            for m in a.get("x_mitre_mutable_elements", [])[:3]:
                print(f"    │    ngưỡng chỉnh được: {m.get('field')} — "
                      f"{m.get('description','')[:60]}")
            print("    └─")

    # ══════════════════════════════════════════════════════════════════
    rule("5. TỪNG MẢNH ĐI VÀO ĐÂU TRONG HỆ THỐNG")
    # ══════════════════════════════════════════════════════════════════
    print("""
  ĐỐI TƯỢNG MITRE              →  CHỖ DÙNG TRONG HỆ THỐNG
  ───────────────────────────────────────────────────────────────────────
  Mã + tên kỹ thuật (T1110)    →  Nhãn mà Security Agent PHẢI gán.
                                  Là giá trị hợp lệ của trường technique_id
                                  trong SecurityAssessment — model không gán
                                  được mã ngoài danh sách (chặn ở tầng kiểu).

  Chiến thuật (Credential      →  Trường `tactic` trong kết luận. Giúp chuyên
  Access)                         viên biết kẻ tấn công đang ở bước nào.

  Mô tả kỹ thuật               →  Đoạn `overview` → nhét vào prompt để model
                                  hiểu kỹ thuật này là gì.

  Luật phát hiện (analytic)    →  HAI việc:
    + ngưỡng chỉnh được            1. Đối chiếu với app/detect/signatures.yaml
                                      MITRE gợi ý FailureThreshold 10-15;
                                      ta đặt 20 (bảo thủ hơn) — trích dẫn được
                                   2. Đoạn `detection` → prompt, để model biết
                                      DẤU HIỆU nào là đáng tin

  Biện pháp khắc phục (M####)  →  Danh sách DUY NHẤT mà model được phép chọn
                                  khuyến nghị. Kèm mã Mxxxx nên khuyến nghị
                                  có căn cứ, không phải lời khuyên chung chung.

  Quan hệ nhánh con            →  Phân biệt T1110.001 (dò một tài khoản) với
                                  T1110.003 (rải nhiều tài khoản). Ánh xạ tới
                                  nhánh con là kết quả ấn tượng hơn hẳn.

  Quan hệ `uses` (nhóm tấn     →  CHƯA DÙNG. Đây là ví dụ thực tế của các nhóm
  công đã dùng kỹ thuật này)      APT — có thể thêm vào prompt làm few-shot,
                                  nhưng hiện chưa cần.""")

    # ══════════════════════════════════════════════════════════════════
    rule("6. KẾT QUẢ SAU KHI LỌC")
    # ══════════════════════════════════════════════════════════════════
    if SUBSET.exists():
        sub = json.loads(SUBSET.read_text(encoding="utf-8"))
        chunks = sub["chunks"]
        ct = Counter(c["metadata"]["chunk_type"] for c in chunks)
        size_full = FULL.stat().st_size / 1024 / 1024
        size_sub = SUBSET.stat().st_size / 1024
        print(f"""
  File gốc  : {size_full:.0f} MB, {len(objs):,} đối tượng, ~200 kỹ thuật
  Sau khi lọc: {size_sub:.0f} KB, {len(chunks)} đoạn, 11 mã trong phạm vi

  Chỉ commit phần đã lọc — file gốc nằm trong .gitignore.
""")
        for k, n in sorted(ct.items()):
            print(f"    {k:14} {n:3} đoạn")

        print("""
  Vì sao cắt thành ĐOẠN NHỎ thay vì giữ nguyên cả trang:
  hỏi "làm sao phát hiện" thì lấy đúng đoạn detection, không kéo theo cả
  trang mô tả. Prompt ngắn và đúng trọng tâm thì model nhỏ làm tốt hơn.""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
