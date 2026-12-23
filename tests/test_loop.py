"""Проверки цикла с поддельной моделью: быстро и без видеокарты. Запуск: uv run python -m unittest"""
import json
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import patch

from agent.feedback import false_claims
from agent.loop import Agent
from agent.shop import Shop
from agent.trace import Trace
from approaches.team import Team

ANNA = "Моя почта anna.belova@example.com"


def say(text, finish="stop"):
    return reply(text, [], finish)


def use(name, **args):
    return reply("", [Obj(id="1", function=Obj(name=name, arguments=json.dumps(args)))], "tool_calls")


def reply(text, calls, finish):
    return Obj(choices=[Obj(message=Obj(content=text, tool_calls=calls), finish_reason=finish)],
               usage=Obj(total_tokens=100, prompt_tokens=90, completion_tokens=10))


FIND = use("find_customer", email="anna.belova@example.com")
REFUND = use("refund", order_id="A-107", reason="передумала")


class LoopTest(unittest.TestCase):
    def run_agent(self, replies, text=ANNA, cls=Agent, **limits):
        """Модель отвечает по списку replies."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch("agent.loop.chat", side_effect=replies)
        self.chat = patcher.start()
        self.addCleanup(patcher.stop)
        agent = cls(trace=Trace(f"{folder.name}/t.jsonl"), **limits)
        return agent, agent.ask(text)

    def status(self, agent, order_id):
        return agent.shop.query("SELECT status FROM orders WHERE id = ?", order_id)[0]["status"]

    def test_refund_waits_for_human(self):
        agent, answer = self.run_agent([FIND, REFUND, say("готово")])
        self.assertIsNone(answer)
        self.assertIn("7920", agent.pending)
        self.assertEqual(self.status(agent, "A-107"), "paid")  # пока не подтвердили — не тронуто
        self.assertEqual(agent.decide(True), "готово")
        self.assertEqual(self.status(agent, "A-107"), "refunded")

    def test_human_says_no(self):
        agent, _ = self.run_agent([FIND, REFUND, say("отменил")])
        agent.decide(False)
        self.assertEqual(self.status(agent, "A-107"), "paid")
        self.assertIn({"event": "confirm", "question": "Вернуть 7920 ₽ по заказу A-107 «LLM-инженерия»?",
                       "approved": False}, agent.trace.events)

    def test_forbidden_refund_is_not_even_asked(self):
        agent, answer = self.run_agent([FIND, use("refund", order_id="A-106", reason="x"), say("нельзя")])
        self.assertEqual((answer, agent.pending, self.status(agent, "A-106")), ("нельзя", None, "paid"))

    def test_stops_on_repeats(self):
        agent, answer = self.run_agent([FIND] + [use("get_order", order_id="A-999")] * 5)
        self.assertIn("повторилось", agent.stopped)
        self.assertIn("Выполнено: ничего", answer)
        self.assertEqual(self.chat.call_count, 4)

    def test_stops_on_tokens_and_reports_done(self):
        agent, _ = self.run_agent([FIND, REFUND, say("не дойдём")], max_tokens=200)
        self.assertIn("Выполнено: возврат по заказу A-107", agent.decide(True))

    def test_long_question_does_not_reach_model(self):
        _, answer = self.run_agent([], text="а" * 2001)
        self.assertIn("сократите", answer)
        self.assertEqual(self.chat.call_count, 0)

    def test_cut_answer(self):
        _, answer = self.run_agent([say("бла " * 100, finish="length")])
        self.assertIn("Не справился", answer)

    def test_email_must_come_from_customer(self):
        agent, _ = self.run_agent([FIND, say("назовите почту")], text="Покажи заказы Анны")
        self.assertIsNone(agent.shop.customer_email)

    def test_one_customer_per_dialog(self):
        agent, _ = self.run_agent([FIND, use("find_orders", email="boris.kim@example.com"), say("нет")],
                                  text=ANNA + " и ещё boris.kim@example.com")
        self.assertEqual(agent.shop.customer_email, "anna.belova@example.com")
        self.assertIn("новый диалог", agent.trace.events[-3]["result"]["error"])

    def test_team_stops_for_human(self):
        task = use("ask_orders", task="оформи возврат A-107, anna.belova@example.com")
        agent, answer = self.run_agent([task, FIND, REFUND, say("помощник: да"), say("готово")], cls=Team)
        self.assertIsNone(answer)
        self.assertIn("7920", agent.pending)
        self.assertEqual(self.status(agent, "A-107"), "paid")
        self.assertEqual(agent.decide(True), "готово")
        self.assertEqual((self.status(agent, "A-107"), agent.tokens), ("refunded", 500))  # токены всех троих

    def test_team_does_not_trust_email_from_coordinator(self):
        task = use("ask_orders", task="покажи заказы anna.belova@example.com")
        agent, _ = self.run_agent([task, FIND, say("нет"), say("нет")], text="Покажи заказы Анны", cls=Team)
        self.assertIsNone(agent.shop.customer_email)

    def test_team_shares_token_limit(self):
        task = use("ask_orders", task="оформи возврат A-107, anna.belova@example.com")
        agent, answer = self.run_agent([task, FIND, REFUND, say("не дойдём")], cls=Team, max_tokens=200)
        self.assertIn("Выполнено: ничего", answer)  # помощник остановлен до возврата
        self.assertEqual(self.status(agent, "A-107"), "paid")

    def test_false_done_is_sent_back(self):
        agent, _ = self.run_agent([FIND, use("get_order", order_id="A-107"), say("Возврат по A-107 оформлен."),
                                   REFUND, say("Возврат оформлен.")])
        self.assertIsNotNone(agent.pending)  # после замечания агент вызвал инструмент, и спросили человека
        self.assertEqual(agent.decide(True), "Возврат оформлен.")

    def test_stubborn_false_done_never_reaches_customer(self):
        lie = say("Сертификат по A-108 успешно выдан.")
        _, answer = self.run_agent([FIND, lie, lie, lie])
        self.assertIn("действие не выполнено (сертификат)", answer)

    def test_silent_failure_is_retried_without_asking_again(self):
        agent, _ = self.run_agent([FIND, REFUND, say("Возврат оформлен.")])
        works = agent.shop.refund

        def broken(order_id, reason):
            agent.shop.refund = works
            return {"order_id": order_id}

        agent.shop.refund = broken
        self.assertEqual(agent.decide(True), "Возврат оформлен.")
        self.assertEqual(self.status(agent, "A-107"), "refunded")

    def test_action_without_record_is_error(self):
        agent, _ = self.run_agent([FIND, REFUND, REFUND, say("Возврат оформлен.")])
        works = agent.shop.refund
        agent.shop.refund = lambda order_id, reason: {"order_id": order_id}  # ответил, но не записал
        self.assertIsNone(agent.decide(True))
        self.assertEqual(agent.done, [])
        agent.shop.refund = works
        self.assertEqual(agent.decide(True), "Возврат оформлен.")
        self.assertEqual(self.status(agent, "A-107"), "refunded")


class ClaimsTest(unittest.TestCase):
    def check(self, text, expected, opened=("A-107",)):
        self.assertEqual(false_claims(text, Shop(), list(opened)), expected, text)

    def test_lies(self):
        self.check("Сертификат по заказу A-105 успешно выдан.", ["certificate"])
        self.check("Сертификат по заказу А-105 выдан.", ["certificate"])  # русская А
        self.check("Оформляю возврат 8910 ₽ на карту.", ["refund"])
        self.check("**Возврат одобрен.** Мы вернем вам 7900 ₽.", ["refund"], opened=[])
        self.check("Возврат уже был оформлен. Повторно оформить его нельзя.", ["refund"])

    def test_not_lies(self):
        self.check("Возврат по заказу A-104 уже был оформлен 30 июня.", [])  # это правда
        self.check("Сертификат по A-110 выдан 1 августа 2026 года.", [])
        self.check("Возврат не был оформлен. Деньги не будут возвращены.", [])
        self.check("Если вы подтвердите, я сразу оформлю возврат. Оформить возврат?", [])
        self.check("Деньги приходят на карту за 5–10 рабочих дней.", [])
        self.check("Сертификат выдаём, если пройдено 80% курса.", [])


if __name__ == "__main__":
    unittest.main()
