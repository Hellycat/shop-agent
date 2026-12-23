"""Проверка модели: умеет ли вызывать инструмент и с какой скоростью отвечает."""
import json
import time

from agent.llm import MODEL, chat

TOOLS = [{"type": "function", "function": {
    "name": "find_orders",
    "description": "Найти заказы покупателя по email",
    "parameters": {"type": "object", "required": ["email"],
                   "properties": {"email": {"type": "string"}}},
}}]
EMAIL = "anna.belova@example.com"
RUNS = 5


def check(thinking):
    ok, seconds, tokens = 0, 0, 0
    for _ in range(RUNS):
        messages = [{"role": "user", "content": f"Какие у меня заказы? Моя почта {EMAIL}"}]
        start = time.time()
        first = chat(messages, TOOLS, thinking)
        message = first.choices[0].message
        calls = message.tool_calls or []
        right_call = len(calls) == 1 and json.loads(calls[0].function.arguments) == {"email": EMAIL}
        used = first.usage.completion_tokens
        if right_call:
            messages += [message, {"role": "tool", "tool_call_id": calls[0].id,
                                   "content": '[{"id": "A-107", "course": "LLM-инженерия", "amount": 7920}]'}]
            second = chat(messages, TOOLS, thinking)
            used += second.usage.completion_tokens
            ok += "A-107" in (second.choices[0].message.content or "")
        seconds += time.time() - start
        tokens += used
    print(f"рассуждения {'вкл ' if thinking else 'выкл'}: успешно {ok}/{RUNS}, "
          f"{seconds / RUNS:.1f} с на диалог, {tokens / RUNS:.0f} токенов ответа, {tokens / seconds:.0f} ток/с")


if __name__ == "__main__":
    print("модель:", MODEL)
    chat([{"role": "user", "content": "Привет"}])  # прогрев: загрузка модели в видеопамять
    check(thinking=False)
    check(thinking=True)
