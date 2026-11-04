"""Đo độ trễ luồng điều tra theo từng bước, với LLM thật.

    PYTHONPATH=. uv run python scripts/bench_investigation.py [--runs 3] [--auto-approve]

Gọi thẳng run_graph/approve (bỏ qua HTTP, đăng nhập, PostgreSQL). Một lớp bọc
quanh LLMProvider đo từng lượt gọi mô hình — không sửa mã của hệ thống.

Với mỗi câu hỏi in: thời gian lập kế hoạch, số lượt LLM, số lượt công cụ, thời
gian thực thi, thời gian Security Agent. Cuối cùng p50/p95.
"""
from __future__ import annotations

import argparse
import statistics as st
import time

from app.agents.graph import approve, run_graph
from app.agents.state import RunState, RunStatus
from app.api.deps import build_graph_context
from app.query.executor import data_max_timestamp

QUESTIONS = [
    "Có bao nhiêu lần đăng nhập thất bại trong 24 giờ qua?",
    "Đêm qua có IP nào đăng nhập hỏng nhiều lần rồi sau đó đăng nhập thành công không?",
    "IP nào quét nhiều đường dẫn web nhất?",
]


class Timed:
    """Bọc provider, ghi thời gian từng lượt gọi LLM."""

    def __init__(self, inner):
        self._inner, self.calls = inner, []

    def __getattr__(self, k):
        v = getattr(self._inner, k)
        if k in ("call_with_tools", "structured") and callable(v):
            def w(*a, **kw):
                t = time.perf_counter()
                try:
                    return v(*a, **kw)
                finally:
                    self.calls.append((time.perf_counter() - t) * 1000)
            return w
        return v


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def node_ms(s: RunState, name: str) -> int:
    return sum(x.duration_ms for x in s.steps if x.node == name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--tenant", default="acme")
    ap.add_argument("--limit", type=int, default=len(QUESTIONS))
    a = ap.parse_args()
    rows = []
    for q in QUESTIONS[:a.limit]:
        for i in range(a.runs):
            g = build_graph_context()
            g.provider = Timed(g.provider)
            g.security_provider = g.provider
            g.now = data_max_timestamp(a.tenant)
            s = RunState(session_id=f"bench-{i}", tenant_id=a.tenant,
                         user_id=1, prompt=q)
            t0 = time.perf_counter()
            s = run_graph(s, g)
            plan_total = (time.perf_counter() - t0) * 1000
            plan_llm = len(g.provider.calls)
            if s.status is not RunStatus.AWAITING_APPROVAL:
                print(f"[{q[:40]}] dừng ở {s.status.value}: {s.error[:120] or s.clarification_question[:120]}")
                continue
            t1 = time.perf_counter()
            s = approve(s, g, approved_by=1)
            post_total = (time.perf_counter() - t1) * 1000
            r = dict(q=q[:38], plan=plan_total, plan_llm=plan_llm,
                     plan_tools=sum(1 for c in s.tool_calls if c.agent == "data"),
                     attempts=s.plan_attempts, execute=node_ms(s, "execute"),
                     security=node_ms(s, "security"), post=post_total,
                     sec_llm=len(g.provider.calls) - plan_llm,
                     sec_tools=sum(1 for c in s.tool_calls if c.agent == "security"),
                     llm_ms=sum(g.provider.calls), status=s.status.value)
            rows.append(r)
            print(f"[{r['q']}] plan {r['plan']:6.0f}ms ({r['plan_llm']} LLM, "
                  f"{r['plan_tools']} tool, {r['attempts']} lần) | execute {r['execute']}ms | "
                  f"security {r['security']}ms ({r['sec_llm']} LLM) | {r['status']}")
            print('   từng lượt LLM (ms):', [int(x) for x in g.provider.calls]); print('   công cụ:', [(c.agent[0], c.tool_name) for c in s.tool_calls])
    if not rows:
        return
    print("\n=== tổng hợp ===")
    for k, label in [("plan", "gửi câu hỏi -> chờ duyệt"), ("post", "duyệt -> xong hết"),
                     ("security", "  trong đó Security Agent"), ("execute", "  trong đó execute")]:
        v = [r[k] for r in rows]
        print(f"{label:<28} p50 {st.median(v):7.0f} ms  p95 {pct(v, .95):7.0f} ms")
    print(f"số lượt LLM / câu hỏi        TB {st.mean(r['plan_llm'] + r['sec_llm'] for r in rows):.1f}")
    print(f"thời gian LLM / tổng         {sum(r['llm_ms'] for r in rows) / sum(r['plan'] + r['post'] for r in rows):.0%}")


if __name__ == "__main__":
    main()
