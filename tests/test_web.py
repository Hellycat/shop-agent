"""Веб-чат с поддельной моделью: uv run --group web python -m unittest"""
import unittest
from unittest.mock import patch

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    raise unittest.SkipTest("streamlit не установлен")

from tests.test_loop import FIND, REFUND, say


class WebTest(unittest.TestCase):
    def refund(self, button):
        with patch("agent.loop.chat", side_effect=[FIND, REFUND, say("Ответ агента")]):
            app = AppTest.from_file("../web.py").run()
            app.chat_input[0].set_value("anna.belova@example.com, верните деньги за A-107").run()
            self.assertIn("7920", app.warning[0].value)
            self.assertTrue(app.chat_input[0].disabled)  # пока ждём решения, писать нельзя
            app.button(key=button).click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.warning)
        self.assertIn("Ответ агента", [t.value for t in app.text])
        return app.session_state.agent.shop.query("SELECT status FROM orders WHERE id = 'A-107'")[0]["status"]

    def test_yes(self):
        self.assertEqual(self.refund("Да"), "refunded")

    def test_no(self):
        self.assertEqual(self.refund("Нет"), "paid")


if __name__ == "__main__":
    unittest.main()
