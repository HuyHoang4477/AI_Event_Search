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


#!/usr/bin/env python
"""Kiem nha cung cap LLM dang cau hinh co goi duoc khong.

    uv run python scripts/check_llm.py
    uv run python scripts/check_llm.py --provider deepseek --model deepseek-chat

Goi that 2 lan: mot lan sinh van ban, mot lan ep sinh JSON dung mau. Dung de
xac nhan khoa API va endpoint truoc khi chay Data Agent.
"""

import argparse
import pathlib
import sys

# Chay truc tiep tu scripts/ thi thu muc goc khong nam tren sys.path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pydantic import BaseModel, Field  # noqa: E402


class Probe(BaseModel):
    """Mau nho de thu kha nang sinh JSON dung cau truc."""

    technique_id: str = Field(description="Ma ky thuat MITRE, vi du T1110")
    confidence: str = Field(description="low | medium | high")
    reason: str


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    ap.add_argument("--model")
    args = ap.parse_args()

    from app.config import Settings, settings
    from app.llm.base import LLMError, system, user
    from app.llm.registry import build_provider, provider_info

    cfg = settings
    if args.provider:
        cfg = Settings(llm_provider=args.provider,
                       llm_model=args.model or "",
                       llm_api_key=settings.llm_api_key,
                       llm_base_url=settings.llm_base_url)

    try:
        p = build_provider(cfg, model=args.model)
    except LLMError as e:
        print(f" Khong khoi tao duoc: {e}")
        return 1

    info = provider_info(p)
    print(f"\n Nha cung cap : {info['provider']}")
    print(f" Model        : {info['model']}")
    print(f" Che do ep JSON: {info['structured_mode']}")
    print(f" Che do goi tool: {info['tool_mode']}\n")

    msgs = [system("Ban la tro ly phan tich an ninh mang. Tra loi ngan gon."),
            user("Mot IP thuc hien 87 lan dang nhap SSH that bai vao cung mot "
                 "tai khoan, roi dang nhap thanh cong. Day la ky thuat MITRE nao?")]

    try:
        r = p.complete(msgs, max_tokens=200)
        print(f" [v] complete()   {r.latency_ms} ms, "
              f"{r.completion_tokens or '?'} token")
        print(f"     {r.text.strip()[:200]}\n")
    except LLMError as e:
        print(f" [X] complete() hong: {e}")
        return 1

    try:
        r = p.structured(msgs, Probe, max_tokens=300)
        print(f" [v] structured() {r.latency_ms} ms, {r.attempts} lan thu, "
              f"che do {r.structured_mode.value if r.structured_mode else '?'}")
        print(f"     technique_id = {r.parsed.technique_id}")
        print(f"     confidence   = {r.parsed.confidence}")
        if r.repair_log:
            print(f"     da phai sua {len(r.repair_log)} lan: {r.repair_log[0][:80]}")
    except LLMError as e:
        print(f" [X] structured() hong: {e}")
        return 1

    print("\n San sang.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
