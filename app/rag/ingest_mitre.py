"""Lọc và cắt đoạn tri thức MITRE ATT&CK (mục 9.1 của kế hoạch).

Nguồn: https://raw.githubusercontent.com/mitre-attack/attack-stix-data/master/
       enterprise-attack/enterprise-attack.json  (~50 MB, định dạng STIX 2.1)

Chỉ giữ ba kỹ thuật trong phạm vi đề tài (và các nhánh con của chúng), rồi
commit TẬP CON đã lọc — không commit cả file 50 MB.

Mỗi kỹ thuật cắt thành nhiều đoạn ngắn thay vì một khối dài:

    overview        tên, mã, chiến thuật, mô tả
    detection       cách phát hiện (trường x_mitre_detection)
    mitigation_Mxxx mỗi biện pháp khắc phục một đoạn
    data_sources    nguồn dữ liệu cần có

Cắt nhỏ vì truy xuất theo đoạn chính xác hơn theo tài liệu: hỏi "làm sao phát
hiện" thì lấy đúng đoạn detection, không kéo theo cả trang mô tả.

    python -m app.rag.ingest_mitre --input data/mitre/_enterprise-attack-full.json
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
OUT_DIR = REPO / "data" / "mitre"

# Ba kỹ thuật của đề tài, kèm nhánh con. Nhánh con quan trọng: ánh xạ tới
# T1110.003 (rải mật khẩu) là kết quả ấn tượng hơn hẳn ánh xạ tới T1110.
IN_SCOPE = {
    "T1046",                                    # Network Service Discovery
    "T1110", "T1110.001", "T1110.002", "T1110.003", "T1110.004",  # Brute Force
    "T1078", "T1078.001", "T1078.002", "T1078.003", "T1078.004",  # Valid Accounts
}

MAX_CHUNK = 900        # ký tự; đủ một ý, không kéo cả trang


def external_id(obj: dict) -> str:
    for ref in obj.get("external_references", []):
        if ref.get("source_name") == "mitre-attack":
            return ref.get("external_id", "")
    return ""


def external_url(obj: dict) -> str:
    for ref in obj.get("external_references", []):
        if ref.get("source_name") == "mitre-attack":
            return ref.get("url", "")
    return ""


def clean(text: str) -> str:
    """Bỏ cú pháp markdown và trích dẫn của MITRE.

    Trích dẫn dạng (Citation: X) chiếm nhiều chỗ mà không giúp model suy luận;
    bỏ đi để đoạn ngắn lại và đúng trọng tâm hơn.
    """
    if not text:
        return ""
    t = re.sub(r"\(Citation:[^)]*\)", "", text)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)      # [chữ](link) -> chữ
    t = re.sub(r"<code>(.*?)</code>", r"`\1`", t, flags=re.S)
    t = re.sub(r"</?[a-z]+>", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def split_paragraphs(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Cắt theo ranh giới đoạn văn, không cắt giữa câu."""
    out: list[str] = []
    buf = ""
    for para in text.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        if len(buf) + len(para) + 2 <= limit:
            buf = f"{buf}\n\n{para}" if buf else para
        else:
            if buf:
                out.append(buf)
            buf = para[:limit] if len(para) > limit else para
    if buf:
        out.append(buf)
    return out


def build_chunks(bundle: dict) -> list[dict]:
    objects = bundle.get("objects", [])
    by_id = {o.get("id"): o for o in objects}

    techniques = {}
    for o in objects:
        if o.get("type") != "attack-pattern" or o.get("revoked") or o.get("x_mitre_deprecated"):
            continue
        tid = external_id(o)
        if tid in IN_SCOPE:
            techniques[o["id"]] = (tid, o)

    # Quan hệ: kỹ thuật <- biện pháp khắc phục, và kỹ thuật <- thành phần dữ liệu
    mitigations: dict[str, list[dict]] = {}
    detects: dict[str, list[str]] = {}
    for o in objects:
        if o.get("type") != "relationship":
            continue
        target = o.get("target_ref")
        if target not in techniques:
            continue
        src = by_id.get(o.get("source_ref"), {})
        if o.get("relationship_type") == "mitigates" and src.get("type") == "course-of-action":
            mitigations.setdefault(target, []).append(
                {"id": external_id(src), "name": src.get("name", ""),
                 "description": clean(src.get("description", "")),
                 "note": clean(o.get("description", ""))})
        elif o.get("relationship_type") == "detects":
            # ĐÃ VẤP HAI LẦN Ở ĐÂY. Trong bản STIX hiện hành:
            #   - trường `x_mitre_detection` KHÔNG còn tồn tại
            #   - mô tả của chính quan hệ `detects` thì RỖNG
            #   - nội dung thật nằm sâu hai tầng:
            #       kỹ thuật -> detects -> x-mitre-detection-strategy
            #                -> x_mitre_analytic_refs -> x-mitre-analytic
            # Chỉ đọc một tầng thì ra 0 đoạn phát hiện, mà đó là thứ Security
            # Agent cần nhất.
            if src.get("type") != "x-mitre-detection-strategy":
                continue
            analytics = []
            for ref in src.get("x_mitre_analytic_refs", []):
                a = by_id.get(ref)
                if not a or a.get("x_mitre_deprecated"):
                    continue
                # `x_mitre_mutable_elements` là các ngưỡng chỉnh được
                # (TimeWindow, FailureThreshold...) — đối chiếu trực tiếp với
                # app/detect/signatures.yaml của ta.
                knobs = [f"{m.get('field')}: {m.get('description', '')}"
                         for m in a.get("x_mitre_mutable_elements", [])]
                analytics.append({
                    "name": a.get("name", ""),
                    "how": clean(a.get("description", "")),
                    "platforms": a.get("x_mitre_platforms", []),
                    "knobs": knobs,
                })
            detects.setdefault(target, []).append(
                {"component": src.get("name", ""), "analytics": analytics})

    chunks: list[dict] = []
    for stix_id, (tid, o) in sorted(techniques.items(), key=lambda x: x[1][0]):
        name = o.get("name", "")
        tactics = [p.get("phase_name", "") for p in o.get("kill_chain_phases", [])
                   if p.get("kill_chain_name") == "mitre-attack"]
        url = external_url(o)
        meta_base = {"technique_id": tid, "technique_name": name,
                     "tactic": ", ".join(tactics), "url": url}

        # overview
        desc = clean(o.get("description", ""))
        head = (f"{tid} — {name}\n"
                f"Chiến thuật: {', '.join(tactics) or '(không rõ)'}\n\n")
        for i, part in enumerate(split_paragraphs(desc, MAX_CHUNK - len(head))):
            chunks.append({
                "id": f"{tid}:overview:{i}",
                "text": head + part if i == 0 else f"{tid} — {name} (tiếp)\n\n{part}",
                "metadata": {**meta_base, "chunk_type": "overview"},
            })

        # detection — gộp hai nguồn.
        #
        # ĐÃ VẤP: chỉ đọc `x_mitre_detection` thì ra 0 đoạn phát hiện. MITRE đã
        # chuyển nội dung đó sang MÔ TẢ của quan hệ `detects` (nối kỹ thuật với
        # thành phần dữ liệu). Bỏ qua chỗ đó là mất toàn bộ phần "làm sao phát
        # hiện" — thứ Security Agent cần nhất.
        for si, d in enumerate(detects.get(stix_id, [])):
            body = [f"Chiến lược phát hiện: {d['component']}"]
            for a in d.get("analytics", []):
                if not a["how"]:
                    continue
                line = f"\n- {a['how']}"
                if a["platforms"]:
                    line += f"\n  Nền tảng: {', '.join(a['platforms'])}"
                if a["knobs"]:
                    line += "\n  Ngưỡng điều chỉnh được:"
                    line += "".join(f"\n    * {k}" for k in a["knobs"][:4])
                body.append(line)
            if len(body) == 1:      # chỉ có tên chiến lược, không có nội dung
                continue
            for i, part in enumerate(split_paragraphs("\n".join(body))):
                chunks.append({
                    "id": f"{tid}:detection:{si}:{i}",
                    "text": f"{tid} — {name}: CÁCH PHÁT HIỆN\n\n{part}",
                    "metadata": {**meta_base, "chunk_type": "detection",
                                 "strategy": d["component"]},
                })

        # mitigations — nguồn cho phần khuyến nghị của Security Agent
        for m in mitigations.get(stix_id, []):
            body = m["note"] or m["description"]
            if not body:
                continue
            chunks.append({
                "id": f"{tid}:mitigation:{m['id']}",
                "text": (f"{tid} — {name}: BIỆN PHÁP KHẮC PHỤC "
                         f"{m['id']} {m['name']}\n\n{body[:MAX_CHUNK]}"),
                "metadata": {**meta_base, "chunk_type": "mitigation",
                             "mitigation_id": m["id"],
                             "mitigation_name": m["name"]},
            })

        # nguồn dữ liệu cần có
        ds = (o.get("x_mitre_data_sources")
              or [d["component"] for d in detects.get(stix_id, [])])
        if ds:
            chunks.append({
                "id": f"{tid}:data_sources:0",
                "text": (f"{tid} — {name}: NGUỒN DỮ LIỆU CẦN CÓ\n\n"
                         + "\n".join(f"- {d}" for d in sorted(set(ds))[:20])),
                "metadata": {**meta_base, "chunk_type": "data_sources"},
            })

    return chunks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(OUT_DIR / "_enterprise-attack-full.json"))
    ap.add_argument("--out", default=str(OUT_DIR / "attack_subset.json"))
    args = ap.parse_args()

    src = pathlib.Path(args.input)
    if not src.exists():
        print(f" Khong co file {src}.\n"
              f" Tai bang:\n"
              f"   curl -L -o {src} https://raw.githubusercontent.com/"
              f"mitre-attack/attack-stix-data/master/enterprise-attack/"
              f"enterprise-attack.json")
        return 1

    bundle = json.loads(src.read_text(encoding="utf-8"))
    chunks = build_chunks(bundle)
    if not chunks:
        print(" Khong loc duoc ky thuat nao — kiem lai IN_SCOPE.")
        return 1

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(
        {"source": "MITRE ATT&CK Enterprise (STIX 2.1)",
         "spec_version": bundle.get("spec_version", ""),
         "techniques": sorted(IN_SCOPE),
         "chunks": chunks},
        ensure_ascii=False, indent=2), encoding="utf-8")

    by_type: dict[str, int] = {}
    by_tech: dict[str, int] = {}
    for c in chunks:
        by_type[c["metadata"]["chunk_type"]] = by_type.get(
            c["metadata"]["chunk_type"], 0) + 1
        by_tech[c["metadata"]["technique_id"]] = by_tech.get(
            c["metadata"]["technique_id"], 0) + 1

    size_kb = out.stat().st_size / 1024
    print(f"\n Da ghi {out.relative_to(REPO)} ({size_kb:,.0f} KB, "
          f"{len(chunks)} doan)\n")
    print(" Theo loai doan:")
    for k, v in sorted(by_type.items()):
        print(f"   {k:16} {v:3}")
    print("\n Theo ky thuat:")
    for k, v in sorted(by_tech.items()):
        print(f"   {k:14} {v:3} doan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
