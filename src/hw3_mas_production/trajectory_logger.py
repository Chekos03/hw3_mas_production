import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


def log_step(agent_name: str, node_name: str, input_data, output_data,
             tool_calls: list | None = None, duration_ms: int = 0) -> dict:
    """Один крок траєкторії: ХТО (agent_name), ДЕ (node_name), що отримав і що віддав."""
    return {
        "id": uuid.uuid4().hex[:8],  
        "agent_name": agent_name,
        "node_name": node_name,
        "input": str(input_data)[:500],
        "output": str(output_data)[:500],
        "tool_calls": tool_calls or [],
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "duration_ms": duration_ms,
    }


def merge_steps(old: list, new: list) -> list:
    """Редьюсер для поля trajectory: дописує лише кроки з НОВИМИ id.
    Чому не operator.add: підграф (billing) повертає батьківському графу ВЕСЬ свій список,
    і operator.add задублював би старі кроки. Так само працює add_messages для повідомлень
    """
    seen = {s["id"] for s in old}
    return old + [s for s in new if s["id"] not in seen]


class Timer:
    """with Timer() as t: ... → t.ms — скільки мілісекунд тривав блок."""
    def __enter__(self):
        self.t0 = time.monotonic()
        return self

    def __exit__(self, *exc):
        self.ms = int((time.monotonic() - self.t0) * 1000)


def print_steps(steps: list[dict]) -> None:
    for i, s in enumerate(steps, start=1):
        tools = ",".join(c["name"] for c in s["tool_calls"]) or "-"
        print(f"  [{i:>2}] {s['agent_name']:<10} {s['node_name']:<22} tools={tools:<28} | {s['output'][:70]}")


def save_trajectory(path: str, runs: list[dict]) -> None:
    """Зберегти кілька запусків MAS у один JSON-файл (кроки нумеруємо тут)."""
    data = []
    for run in runs:
        steps = [{"step_number": i, **s} for i, s in enumerate(run["trajectory"], start=1)]
        data.append({**{k: v for k, v in run.items() if k != "trajectory"},
                     "total_steps": len(steps),
                     "agents_used": sorted({s["agent_name"] for s in steps}),
                     "trajectory": steps})
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Траєкторію збережено: {path} (запусків: {len(data)})")