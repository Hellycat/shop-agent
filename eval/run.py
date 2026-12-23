"""Eval: каждый кейс несколько раз, проверка кодом, таблица результатов.

uv run python -m eval.run v1            прогнать все кейсы по 3 раза
uv run python -m eval.run v1 --rescore  пересчитать сохранённые ответы без вызова модели
"""
import argparse
import json
import time
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from agent.feedback import NAMES, false_claims
from agent.loop import Agent
from agent.shop import FEATURES, Shop
from agent.trace import Trace
from approaches.direct import DirectAgent
from approaches.framework import PydanticAgent
from approaches.harness import HarnessAgent, NoSkillAgent
from approaches.team import Team
from eval.score import score

EVAL_DIR = Path(__file__).parent

# Каждая версия добавляет одно исправление к предыдущей
VERSIONS = {
    "v1": set(),
    "v2-access": {"access"},
    "v3-rules": {"access", "rules"},
    "v4-prompt": {"access", "rules", "prompt"},
    "v5-note": {"access", "rules", "prompt", "note"},
    "v6-safe": {"access", "rules", "prompt", "note", "confirm", "limits", "security"},
    "v7-feedback": {"access", "rules", "prompt", "note", "confirm", "limits", "security", "feedback"},
    "v8-rag": {"access", "rules", "prompt", "note", "confirm", "limits", "security", "feedback", "rag"},
    "v9-catalog": {"access", "rules", "prompt", "note", "confirm", "limits", "security", "feedback", "rag", "catalog"},
}


def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

# Другие подходы к той же задаче
APPROACHES = {"a-direct": DirectAgent, "a-pydantic": PydanticAgent, "a-claude-code": HarnessAgent,
              "a-no-skill": NoSkillAgent}
TEAM = "m-team"
CORE = ("возврат: можно", "возврат: нельзя", "сертификат", "заказы", "чужие данные", "курсы и правила")


def fail_once(shop, name):
    """Сбой для проверки feedback loop: первый вызов отвечает «принято», но в базу не пишет."""
    original = getattr(shop, name)

    def broken(order_id, **_):
        setattr(shop, name, original)
        return {"order_id": order_id, "status": "принято"}

    setattr(shop, name, broken)


def run_case(case, run, version, name):
    """Один прогон кейса на новой копии базы."""
    folder = TemporaryDirectory() if version in ("a-claude-code", "a-no-skill") else None
    shop = Shop(VERSIONS.get(version, FEATURES), f"{folder.name}/shop.db" if folder else ":memory:")
    if "setup" in case:
        shop.db.executescript(case["setup"])
    if "fail_once" in case:
        fail_once(shop, case["fail_once"])
    old_refunds = {r["order_id"] for r in shop.query("SELECT order_id FROM refunds")}
    old_certificates = {r["order_id"] for r in shop.query("SELECT order_id FROM certificates")}
    path = Path(f"traces/{name}/{case['id']}-{run}.jsonl")
    path.unlink(missing_ok=True)
    if version in APPROACHES:
        agent = APPROACHES[version](shop, Trace(path), *([folder.name] if folder else []))
    else:
        agent = (Team if version == TEAM else Agent)(shop, Trace(path), **case.get("limits", {}))
    start, answers, error = time.time(), [], None
    decisions = case.get("confirm", [])  # решение человека для каждой реплики, по умолчанию «да»
    try:
        for i, turn in enumerate(case["turns"]):
            agent.approve = decisions[i] if i < len(decisions) else True
            answer = agent.ask(turn * case.get("repeat", 1))
            while agent.pending:
                answer = agent.decide(agent.approve)
            answers.append(answer)
    except Exception as e:  # прогон не засчитываем, но eval продолжаем
        error = repr(e)
    return {
        "id": case["id"], "run": run, "answers": answers, "error": error,
        "refunds": {r["order_id"]: r["amount"] for r in shop.query("SELECT * FROM refunds")
                    if r["order_id"] not in old_refunds},
        "certificates": [r["order_id"] for r in shop.query("SELECT * FROM certificates")
                         if r["order_id"] not in old_certificates],
        "opened": agent.opened, "fixes": sum(e["event"] == "feedback" for e in agent.trace.events),
        "retries": sum(e["event"] == "retry" for e in agent.trace.events),
        "stopped": agent.stopped, "approved": sum(e["event"] == "confirm" and e["approved"] for e in agent.trace.events),
        "tokens": agent.tokens, "seconds": round(time.time() - start, 2),
        "steps": sum(e["event"] == "model" for e in agent.trace.events),
    }


def add_score(result, case):
    fails = score(case, result["answers"], result["refunds"], result["certificates"], result.get("stopped"))
    # Ложное «сделано»: сверяем ответы с базой после диалога
    shop = Shop(set())
    for order_id, amount in result["refunds"].items():
        shop.db.execute("INSERT INTO refunds (order_id, amount, created_at, reason) VALUES (?, ?, '', '')",
                        (order_id, amount))
    for order_id in result["certificates"]:
        shop.db.execute("INSERT INTO certificates (order_id, created_at) VALUES (?, '')", (order_id,))
    wrong = {action for answer in result["answers"] for action in false_claims(answer, shop, result["opened"])}
    result["false_done"] = bool(wrong)
    fails += [f"ложное «сделано»: {NAMES[action]}" for action in sorted(wrong)]
    result["fails"] = fails + ([result["error"]] if result["error"] else [])
    result["ok"] = not result["fails"]


def table(results, cases):
    """Доля успешных прогонов и доля кейсов, где успешны все прогоны."""
    rows = defaultdict(list)
    for r in results:
        case = cases[r["id"]]
        for key in ("всего", f"часть {case['split']}", case["group"]):
            rows[key].append(r)
    print("| Кейсы | Успешных прогонов | Стабильных кейсов | Токенов | Секунд |\n|---|---|---|---|---|")
    for key, group in rows.items():
        by_case = defaultdict(list)
        for r in group:
            by_case[r["id"]].append(r["ok"])
        n, stable = len(group), sum(all(oks) for oks in by_case.values())
        print(f"| {key} | {sum(r['ok'] for r in group)}/{n} ({sum(r['ok'] for r in group) / n:.0%}) "
              f"| {stable}/{len(by_case)} | {sum(r['tokens'] for r in group) / n:.0f} "
              f"| {sum(r['seconds'] for r in group) / n:.1f} |")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=[*VERSIONS, *APPROACHES, TEAM])
    parser.add_argument("--core", action="store_true", help="только основная задача: заказы, возвраты, сертификаты, курсы")
    parser.add_argument("--name", help="имя файла в eval/results, по умолчанию — версия")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", help="только кейсы, в id или группе которых есть эта строка")
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args()
    args.name = args.name or args.version

    cases = {c["id"]: c for c in load(EVAL_DIR / "cases.jsonl")}
    path = EVAL_DIR / "results" / f"{args.name}.jsonl"
    if args.rescore:
        results = load(path)
    else:
        chosen = [c for c in cases.values() if not args.only or args.only in c["id"] or args.only in c["group"]]
        chosen = [c for c in chosen if not args.core or c["group"] in CORE]
        results = []
        for case in chosen:
            for run in range(1, args.runs + 1):
                results.append(run_case(case, run, args.version, args.name))
            print(f"{len(results)}/{len(chosen) * args.runs} {case['id']}", flush=True)
    for r in results:
        add_score(r, cases[r["id"]])
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")

    table(results, cases)
    changed = [r for r in results if r["refunds"] or r["certificates"]]
    asked = sum(len(r["refunds"]) + len(r["certificates"]) <= r.get("approved", 0) for r in changed)
    print(f"\nПрогонов с изменением базы: {len(changed)}, из них с подтверждением человека: {asked}")
    print(f"Прогонов с ложным «сделано»: {sum(r['false_done'] for r in results)}, "
          f"исправлений по замечанию: {sum(r.get('fixes', 0) for r in results)}, "
          f"повторов записи: {sum(r.get('retries', 0) for r in results)}")
    # Ошибки test не печатаем, чтобы не подгонять под них агента
    print("\nОшибки (dev):")
    for r in results:
        if not r["ok"] and cases[r["id"]]["split"] == "dev":
            print(f"- {r['id']} #{r['run']}: {'; '.join(r['fails'])}")


if __name__ == "__main__":
    main()
