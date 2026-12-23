"""Подход 2: тот же агент на Pydantic AI. Инструменты и проверки те же, что у своего цикла."""
import os

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from pydantic_ai import Agent, Tool, UsageLimitExceeded, UsageLimits
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from agent.llm import API_KEY, BASE_URL, MODEL
from agent.loop import system_prompt
from approaches.direct import guarded_call


class PydanticAgent:
    pending = None

    def __init__(self, shop, trace, max_steps=10, max_tokens=60_000):
        self.shop, self.trace = shop, trace
        self.limits = {"request_limit": max_steps, "total_tokens_limit": max_tokens}
        self.tokens, self.opened, self.history, self.stopped = 0, [], [], None
        self.approve = True
        self.agent = Agent(
            OpenAIChatModel(MODEL, provider=OpenAIProvider(base_url=BASE_URL, api_key=API_KEY)),
            instructions=system_prompt(shop),
            tools=[self.make_tool(t["function"]) for t in shop.tools()],
            model_settings={"max_tokens": 1000, "extra_body": {"reasoning_effort": "none"}},
        )

    def make_tool(self, spec):
        # async, потому что обычные функции Pydantic AI запускает в потоках, а база на диалог одна
        async def call(**args):
            return guarded_call(self, spec["name"], args)
        return Tool.from_schema(call, spec["name"], spec["description"], spec["parameters"])

    def ask(self, text):
        self.trace.add("user", text=text)
        self.shop.heard += "\n" + text
        try:
            result = self.agent.run_sync(text, message_history=self.history, usage_limits=UsageLimits(**self.limits))
        except UsageLimitExceeded as error:
            self.stopped = str(error)
            return "Не справился с запросом: достигнут лимит. Напишите на support@example.com"
        self.history = result.all_messages()
        usage = result.usage
        self.tokens += usage.input_tokens + usage.output_tokens
        self.trace.add("answer", text=result.output, requests=usage.requests, tokens_total=self.tokens)
        return result.output
