"""Подход 1: прямой вызов модели. Один запрос на сообщение, без инструментов и цикла.
Код сам находит покупателя и кладёт его заказы в промпт, модель возвращает ответ и действие в JSON."""
import json
import re

from agent.llm import chat
from agent.loop import system_prompt
from agent.shop import DANGEROUS

SCHEMA = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["action", "order_id", "reason", "answer"],
    "properties": {
        "action": {"type": "string", "enum": ["none", *DANGEROUS]},
        "order_id": {"type": "string"},
        "reason": {"type": "string"},
        "answer": {"type": "string"},
    }}}}

FORMAT = """

## Формат

Инструментов нет: все данные покупателя уже ниже. Верни JSON:
- action: refund — оформить возврат, issue_certificate — выдать сертификат, none — просто ответить
- order_id и reason — для действия, иначе пустые строки
- answer — текст покупателю. Если action не none, пиши так, будто действие выполнено: программа отправит
  этот текст, только если оно удалось

## Данные покупателя

{data}"""


class DirectAgent:
    pending = stopped = None

    def __init__(self, shop, trace):
        self.shop, self.trace = shop, trace
        self.tokens, self.opened, self.history = 0, [], []
        self.approve = True  # ответ человека, задаёт eval

    def customer_data(self):
        emails = re.findall(r"[\w.+-]+@[\w-]+\.\w+", self.shop.heard)
        if not emails:
            return "Покупатель не назвал email: заказы показать нельзя, спроси email."
        try:
            orders = self.shop.find_orders(self.shop.customer_email or emails[0])
        except ValueError as error:
            return str(error)
        self.opened = [order["order_id"] for order in orders]
        rows = [{**self.shop.get_order(i), "refund_check": self.shop.check_refund(i)} for i in self.opened]
        return json.dumps(rows, ensure_ascii=False) if rows else "Покупатель есть, заказов нет."

    def ask(self, text):
        self.trace.add("user", text=text)
        self.shop.heard += "\n" + text
        self.history.append({"role": "user", "content": text})
        system = system_prompt(self.shop) + FORMAT.format(data=self.customer_data())
        response = chat([{"role": "system", "content": system}, *self.history], response_format=SCHEMA, max_tokens=1000)
        self.tokens += response.usage.total_tokens
        reply = json.loads(response.choices[0].message.content)
        self.trace.add("model", text=reply["answer"], tokens_total=response.usage.total_tokens)
        answer = reply["answer"]
        if reply["action"] != "none":
            args = {"order_id": reply["order_id"]} | ({"reason": reply["reason"]} if reply["action"] == "refund" else {})
            result = guarded_call(self, reply["action"], args)
            if "error" in result:
                answer = f"Действие не выполнено: {result['error']}"
        self.history.append({"role": "assistant", "content": answer})
        self.trace.add("answer", text=answer)
        return answer


def guarded_call(agent, name, args):
    """Вызов инструмента с подтверждением человека. Общий для прямого вызова и Pydantic AI."""
    if name in DANGEROUS and (question := agent.shop.confirm_question(name, args)):
        agent.trace.add("confirm", question=question, approved=agent.approve)
        if not agent.approve:
            return {"error": "покупатель не подтвердил, действие не выполнено"}
    if "order_id" in args:
        agent.opened.append(str(args["order_id"]))
    result = agent.shop.call(name, args)
    agent.trace.add("tool", name=name, args=args, result=result)
    return result
