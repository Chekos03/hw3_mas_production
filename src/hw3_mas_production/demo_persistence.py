import os
import subprocess
import sys

THREAD_ID = "persist-001"
CONFIG = {"configurable": {"thread_id": THREAD_ID}}
QUERY = "Скільки я платитиму щомісяця за замовлення ORD-1002, якщо оформити розстрочку на 12 місяців під 24% річних?"


def crash() -> None:
    from .mas_langgraph import build_app, new_turn

    app = build_app()
    app.checkpointer.delete_thread(THREAD_ID)
    print(f"[процес {os.getpid()}] Етап 1: старт, впадемо посеред плану billing (після кроку 1)")
    for namespace, update in app.stream(new_turn(QUERY, session_id=THREAD_ID), CONFIG,
                                        stream_mode="updates", subgraphs=True, durability="sync"):
        node = next(iter(update))
        where = "/".join(ns.split(":")[0] for ns in namespace) or "main"
        print(f"  виконано вузол {where}/{node}")
        if namespace and node == "replanner":
            print("  💥 КРАХ процесу (os._exit) — як вимкнене світло")
            sys.stdout.flush()  # os._exit не скидає буфер: без цього вивід губиться у файлі
            os._exit(1)


def resume() -> None:
    from .mas_langgraph import build_app, show_result

    app = build_app()
    state = app.get_state(CONFIG, subgraphs=True)
    sub = state.tasks[0].state 
    print(f"[процес {os.getpid()}] Етап 2: знайдено незавершений thread {THREAD_ID}")
    print(f"  наступний вузол: {state.next} → всередині billing: {sub.next}")
    print(f"  план: {sub.values['plan']}")
    print(f"  виконано кроків: {sub.values['current_step']} → {sub.values['results']}"[:200])
    print("  Продовжуємо: app.invoke(None, config)")
    result = app.invoke(None, CONFIG)
    show_result(result)
    planners = sum(1 for s in result["trajectory"] if s["node_name"] == "planner")
    print(f"Планер викликався {planners} раз(и): план не складали заново, продовжили з місця краху.")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "both"
    if mode == "crash":
        crash()
    elif mode == "resume":
        resume()
    else:
        code = subprocess.run([sys.executable, "-m", "hw3_mas_production.demo_persistence", "crash"]).returncode
        print(f"Процес етапу 1 завершився з кодом {code}\n")
        resume()