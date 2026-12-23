"""Команда агентов: координатор говорит с покупателем, помощники работают с заказами и документами.
Все трое — класс Agent с разными промптами и инструментами. База у них общая."""
from agent.loop import CONFIRM, SECURITY, STRICT, Agent
from agent.shop import SHOP_DIR, Shop, tool
from agent.trace import Trace

COORDINATOR = """Ты координатор поддержки магазина онлайн-курсов. С покупателем говоришь только ты: по-русски, коротко и вежливо.
Сам ты не видишь ни заказов, ни документов. Работу делают помощники:

- ask_orders — заказы, возвраты, сертификаты: смотрит базу, проверяет правила и оформляет
- ask_docs — правила магазина и описания курсов: цены, даты, программы, преподаватели

## Как работать

- Помощники видят только твою задачу и последнее сообщение покупателя. Передай задачу целиком: email, номер заказа, причину и чего хочет покупатель
- Просит оформить — так и поручи: «оформи возврат», а не «проверь». Подтверждение у покупателя программа спросит сама
- Нужен заказ, а email покупатель не назвал — спроси email. Не придумывай его
- О заказах, курсах и правилах отвечай только со слов помощников и не теряй из них суммы, даты и причины
- Пиши, что возврат оформлен или сертификат выдан, только если это сообщил ask_orders
- Вопрос не о магазине — помощников не зови, ответь только «Напишите на support@example.com»"""

ORDERS = """Ты помощник «заказы» в поддержке магазина онлайн-курсов. Задачи тебе даёт координатор, отвечай ему коротко и точно:
номера заказов, суммы, даты, причины. Данные о заказах бери только из инструментов.

{rules}"""

DOCS = """Ты помощник «документы» в поддержке магазина онлайн-курсов. Вопросы тебе задаёт координатор.
Отвечай коротко и только по документам ниже, на все части вопроса. Нет в документах — так и скажи.

{rules}

{courses}"""

HELPER_TOOLS = [
    tool("ask_orders", "Поручить помощнику задачу о заказах, возврате или сертификате",
         task="задача целиком: email, номер заказа, причина, что сделать"),
    tool("ask_docs", "Спросить помощника о правилах магазина или курсах", task="вопрос целиком"),
]


class NamedTrace:
    """Общий трейс, в каждое событие добавляем имя агента."""

    def __init__(self, trace, agent):
        self.trace, self.agent = trace, agent

    def add(self, event, **data):
        self.trace.add(event, agent=self.agent, **data)


class Team(Agent):
    def __init__(self, shop=None, trace=None, **limits):
        shop, trace = shop or Shop(), trace or Trace()
        super().__init__(shop, trace, prompt=COORDINATOR + SECURITY, tools=HELPER_TOOLS, **limits)
        docs = {name: (SHOP_DIR / f"{name}.md").read_text(encoding="utf-8") for name in ("rules", "courses")}
        self.helpers = {
            "ask_orders": Agent(shop, NamedTrace(trace, "заказы"), ORDERS.format(**docs) + STRICT + CONFIRM + SECURITY),
            "ask_docs": Agent(shop, NamedTrace(trace, "документы"), DOCS.format(**docs), tools=[]),
        }
        for helper in self.helpers.values():
            helper.opened, helper.done = self.opened, self.done
            helper.limits.max_question_chars = 2 * self.limits.max_question_chars  # задача + сообщение покупателя
        self.result = None  # ответ помощника

    def ask(self, text, from_customer=True):
        self.customer_text = text
        return super().ask(text, from_customer)

    def needs_confirm(self, call):
        """Цикл вызывает этот метод перед каждым инструментом, поэтому помощника запускаем здесь.
        Если помощнику нужен ответ человека, его вопрос возвращаем как вопрос всей команды."""
        helper, args = self.helpers.get(call["name"]), call["args"]
        if not helper:
            self.result = {"error": f"инструмента {call['name']} нет"}
        elif not isinstance(args, dict) or not isinstance(args.get("task"), str):
            self.result = {"error": "нужен параметр task — текст задачи"}
        else:
            # Координатор может исказить email или номер заказа, поэтому добавляем исходное сообщение
            task = f"{args['task']}\n\nПоследнее сообщение покупателя дословно: «{self.customer_text}»"
            return self.run(helper, lambda: helper.ask(task, from_customer=False))

    def decide(self, approved):
        """Ответ человека передаём помощнику, который задал вопрос."""
        helper = self.helpers[self.calls[0]["name"]]
        self.pending = self.run(helper, lambda: helper.decide(approved))
        if self.pending:
            return None
        self.call_tool(self.calls.pop(0))
        return self.loop()

    def run(self, helper, step):
        """Запустить помощника с остатком токенов команды. Возвращает вопрос человеку, если он есть."""
        before = helper.tokens
        helper.limits.max_tokens = before + self.limits.max_tokens - self.tokens
        self.result = {"answer": step()}
        self.tokens += helper.tokens - before
        return helper.pending

    def call_tool(self, call, result=None):
        super().call_tool(call, result or self.result)
