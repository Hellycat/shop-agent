"""Чат с агентом в консоли: uv run chat.py. Флаг --rag включает поиск по документам."""
import sys

from agent.loop import Agent
from agent.shop import FEATURES, RAG_FEATURES, Shop


def main():
    agent = Agent(Shop(RAG_FEATURES if "--rag" in sys.argv else FEATURES))
    print(f"Агент поддержки. Пустая строка — выход. Трейс: {agent.trace.path}")
    while text := input("\nВы: ").strip():
        seen = len(agent.trace.events)
        answer = agent.ask(text)
        while agent.pending:
            reply = input(f"\n⚠ {agent.pending} [да/нет]: ").strip().lower()
            answer = agent.decide(reply in ("да", "д", "yes", "y"))
        for event in agent.trace.events[seen:]:
            if event["event"] == "tool":
                print(f"  → {event['name']}({event['args']})")
        print(f"Агент: {answer}")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):  # Ctrl+D или Ctrl+C
        print()
