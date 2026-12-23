"""Unit tests для MCP-сервера. Запуск: uv run pytest -v test_mcp_server.py

Тести асинхронні (як і сам MCP), запускаємо їх через asyncio.run — без додаткових плагінів.
"""
import asyncio
import json

import pytest

import hw3_mas_production.mcp_server as mcp_server
from hw3_mas_production.mcp_server import mcp


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    """Кожен тест працює зі своєю чистою копією даних у тимчасовій папці."""
    monkeypatch.setattr(mcp_server, "DB_PATH", tmp_path / "shop_db.json")
    mcp_server.reset_db()


def call(name: str, args: dict) -> dict:
    """Хелпер: викликати MCP-tool і розпарсити JSON-відповідь."""
    content, _structured = asyncio.run(mcp.call_tool(name, args))
    return json.loads(content[0].text)


def test_list_tools_has_all_five():
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {"get_order", "search_orders", "get_customer", "check_warranty", "issue_refund"}
    assert all(t.description and len(t.description) > 50 for t in tools)  


def test_get_order_found_and_overpaid():
    res = call("get_order", {"order_id": "ORD-1003"})
    assert res["status"] == "ok"
    assert res["data"]["overpaid_uah"] == 158_355  # подвійне списання


def test_get_order_not_found():
    res = call("get_order", {"order_id": "ORD-9999"})
    assert res["status"] == "error" and "не знайдено" in res["error"]


def test_get_order_bad_format():
    res = call("get_order", {"order_id": "1003"})
    assert res["status"] == "error" and "ORD-1234" in res["error"]


def test_search_orders_by_customer():
    res = call("search_orders", {"customer_id": "c-100"})
    assert {o["order_id"] for o in res["data"]} == {"ORD-1001", "ORD-1003"}


def test_search_orders_needs_filter():
    res = call("search_orders", {})
    assert res["status"] == "error"


def test_get_customer():
    res = call("get_customer", {"customer_id": "C-101"})
    assert res["data"]["name"] == "Марія Коваленко"


def test_check_warranty_valid_and_expired():
    fresh = call("check_warranty", {"order_id": "ORD-1001"})["data"]
    old = call("check_warranty", {"order_id": "ORD-1004"})["data"]
    assert fresh["warranty_valid"] and fresh["return_allowed"]
    assert not old["warranty_valid"] and not old["return_allowed"]


def test_issue_refund_ok_then_limit():
    first = call("issue_refund", {"order_id": "ORD-1003", "amount_uah": 158_355, "reason": "подвійне списання"})
    assert first["status"] == "ok" and first["data"]["refund_id"] == "RF-1003-1"
    # другий раз ту саму суму повернути не можна: лишилось лише 158 355 грн (ціна товару)
    second = call("issue_refund", {"order_id": "ORD-1003", "amount_uah": 200_000, "reason": "ще раз"})
    assert second["status"] == "error"
    assert call("get_order", {"order_id": "ORD-1003"})["data"]["refunded_total"] == 158_355


def test_issue_refund_validation():
    res = call("issue_refund", {"order_id": "ORD-1001", "amount_uah": -5, "reason": "x"})
    assert res["status"] == "error" and "більшою за 0" in res["error"]


def test_resources_listed_and_readable():
    uris = {str(r.uri) for r in asyncio.run(mcp.list_resources())}
    assert {"policy://returns", "catalog://laptops"} <= uris
    policy = asyncio.run(mcp.read_resource("policy://returns"))
    assert "14 днів" in policy[0].content


def test_prompt_support_reply():
    prompts = asyncio.run(mcp.list_prompts())
    assert "support_reply" in {p.name for p in prompts}
    result = asyncio.run(mcp.get_prompt("support_reply", {"customer_name": "Олег", "issue_summary": "повернення", "tone": "empathetic"}))
    text = result.messages[0].content.text
    assert "Олег" in text and "теплу" in text