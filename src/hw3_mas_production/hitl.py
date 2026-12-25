from langchain_core.messages import AIMessage
from langgraph.types import interrupt

from .guardrails import tool_guardrail
from .trajectory_logger import Timer, log_step

EDITABLE_FIELDS = {"amount_uah", "reason"}


def approval_gate(state: dict) -> dict:
    "Показує людині ризикову дію, чекає апруву/реджекту/редаугвання"
    from .mas_langgraph import TOOLS_BY_NAME
    action = state["pending_action"]
    agent = state["current_agent"]
    step_no = state["current_step"] + 1

    decision = interrupt({
        "message" : "Підтвердити ризикову дію",
        "tool" : action["tool"],
        "args" : action["args"],
        "agent_name": agent,
        "options" : "approve | reject | edit (змінювати можна: amount_uah, reason)",
    })
    if not isinstance(decision, dict):
        decision = {}
    choice = str(decision.get("action" , "reject")).strip().lower()
    args = dict(action["args"])
    note = ""

    if choice == "edit":
        edits = decision.get("args", {})
        ignored = sorted(set(edits) - EDITABLE_FIELDS)
        args.update({k: v for k, v in edits.items() if k in EDITABLE_FIELDS})
        if ignored:
            note = f"(змінювати не можна проігноровано: {', '.join(ignored)})"

    with Timer() as t:
        if choice in {"approve", "edit"}:
            if not tool_guardrail(agent, action["tool"]):
                result = f"ЗАБЛОКОВАНО: агент {agent} не має права на {action['tool']}"
            else:
                result = TOOLS_BY_NAME[action["tool"]].invoke(args) + note
        else:
            reason = decision.get("reason", "без пояснення")
            result = f"ВІДХИЛИНО людиною ({reason}. Дію {action['tool']} НЕ виконано)"
    
    line = f"Крок {step_no}: {action['tool']}({args}) -> {result}"
    return {
        "pending_action": None,
        "current_step": step_no,
        "results": [*state["results"], line],
        "trajectory": [log_step(agent, "approval_gate", f"{choice}: {action['tool']}", result,
                                [{"name": action["tool"], "args": args}], t.ms)],
    }


# Демо: approve / reject / edit на запиті про подвійне списання
def main() -> None:
    from langgraph.types import Command

    from .mas_langgraph import build_app, new_turn, show_result
    from .mcp_server import reset_db

    query = "З мене двічі списали гроші за замовлення ORD-1003. Поверніть, будь ласка, зайве."
    scenarios = [
        ("approve", {"action": "approve"}),
        ("reject", {"action": "reject", "reason": "спершу перевірити виписку банку"}),
        ("edit", {"action": "edit", "args": {"amount_uah": 100_000, "order_id": "ORD-1001"}}),
    ]
    app = build_app()
    for name, decision in scenarios:
        reset_db()  # кожен сценарій з чистими даними
        config = {"configurable": {"thread_id": f"hitl-{name}"}}
        app.checkpointer.delete_thread(f"hitl-{name}")
        print(f"\n=== Сценарій {name.upper()} ===")
        result = app.invoke(new_turn(query, session_id=f"hitl-{name}"), config)
        pause = result["__interrupt__"][0].value
        print(f"ПАУЗА: агент {pause['agent_name']} хоче {pause['tool']}({pause['args']})")
        print(f"Рішення людини: {decision}")
        result = app.invoke(Command(resume=decision), config)
        show_result(result)


if __name__ == "__main__":
    main()
