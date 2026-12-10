"""Regression tests for dynamic Data Agent tools and budgets."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.agents import data_agent
from app.config import Settings
from app.tools.data_tools import build_data_registry
from app.tools.loop import LoopOutcome

NOW = dt.datetime(2026, 3, 7, 12, 33, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Top IP đăng nhập thất bại trong 24 giờ qua", set()),
        ("Dữ liệu SSH cũ nhất từ khi nào?", {"get_time_bounds"}),
        ("Liệt kê giá trị protocol đang có", {"get_distinct_values"}),
        (
            "Từ khi nào có log và liệt kê các protocol đang có?",
            {"get_time_bounds", "get_distinct_values"},
        ),
        ("Tìm phiếu truy vấn mẫu cho câu hỏi tương tự", {"search_examples"}),
        ("Câu hỏi mơ hồ: có gì bất thường không?", set()),
    ],
)
def test_chon_helper_theo_tin_hieu_cau_hoi(prompt, expected):
    assert data_agent._optional_tools_for_prompt(prompt) == expected


def test_budget_chi_tang_khi_can_nhieu_helper():
    assert data_agent._tool_budget(set(), configured_max=2) == 1
    assert data_agent._tool_budget({"get_time_bounds"}, configured_max=2) == 1
    assert data_agent._tool_budget(
        {"get_time_bounds", "get_distinct_values"}, configured_max=2
    ) == 2
    assert data_agent._tool_budget(
        {"get_time_bounds", "get_distinct_values", "search_examples"},
        configured_max=2,
    ) == 2


def test_registry_mac_dinh_chi_co_cong_cu_ket_thuc():
    reg = build_data_registry(set())
    assert set(reg.names()) == {"submit_query", "ask_clarification"}
    assert reg.terminal_names() == {"submit_query", "ask_clarification"}


def test_registry_chi_bat_helper_duoc_chon():
    reg = build_data_registry({"get_time_bounds"})
    assert set(reg.names()) == {
        "get_time_bounds", "submit_query", "ask_clarification"
    }


@pytest.mark.parametrize(
    ("prompt", "expected_helpers", "expected_budget"),
    [
        ("Top IP đăng nhập thất bại trong 24 giờ qua", set(), 1),
        ("Dữ liệu SSH cũ nhất từ khi nào?", {"get_time_bounds"}, 1),
        (
            "Từ khi nào có log và liệt kê các protocol đang có?",
            {"get_time_bounds", "get_distinct_values"},
            2,
        ),
    ],
)
def test_plan_gui_dung_registry_budget_va_prompt_dong(
    monkeypatch, prompt, expected_helpers, expected_budget
):
    seen = {}

    def fake_loop(provider, registry, messages, ctx, *, max_tool_calls):
        seen["tools"] = set(registry.names())
        seen["budget"] = max_tool_calls
        seen["system_prompt"] = messages[0].content
        return LoopOutcome(
            status="clarify",
            args=SimpleNamespace(question="Cần làm rõ", suggestions=[]),
            llm_calls=1,
        )

    monkeypatch.setattr(data_agent, "run_agent_loop", fake_loop)
    result = data_agent.plan(
        prompt,
        provider=SimpleNamespace(name="fake"),
        tenant="acme",
        now=NOW,
        cfg=Settings(),
    )

    assert result.status == "clarify"
    assert seen["tools"] == expected_helpers | {
        "submit_query", "ask_clarification"
    }
    assert seen["budget"] == expected_budget
    assert "BẢNG v_auth_1m" in seen["system_prompt"]
    assert "source_ip" in seen["system_prompt"]
    assert "{tool_guidance}" not in seen["system_prompt"]
