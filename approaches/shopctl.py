"""Инструменты магазина как команда для Claude Code. База и состояние диалога
хранятся между вызовами в папке SHOP_STATE (по умолчанию .shop-state)."""
import json
import os
import sys
from pathlib import Path

from agent.shop import FEATURES, SHOP_DIR, Shop

DOCS = ("rules", "courses")


def main():
    folder = Path(os.environ.get("SHOP_STATE", ".shop-state"))
    folder.mkdir(exist_ok=True)
    state_file = folder / "state.json"
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    # heard записывает eval. В обычной сессии Claude Code его нет, поэтому проверка email там выключена
    shop = Shop(FEATURES if "heard" in state else FEATURES - {"security"}, folder / "shop.db")
    shop.heard, shop.customer_email = state.get("heard", ""), state.get("customer_email")
    tools = {t["function"]["name"]: t["function"]["parameters"]["required"] for t in shop.tools()}

    name, values = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if name == "docs" and values and values[0] in DOCS:
        print((SHOP_DIR / f"{values[0]}.md").read_text(encoding="utf-8"))
        return
    if name not in tools or len(values) != len(tools[name]):
        print("Команды:\n  docs rules | docs courses\n" +
              "\n".join(f"  {n} {' '.join(p.upper() for p in params)}" for n, params in tools.items()))
        sys.exit(2)
    args = dict(zip(tools[name], values))
    result = shop.call(name, args)
    state["customer_email"] = shop.customer_email
    state.setdefault("log", []).append({"name": name, "args": args, "result": result})
    state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
