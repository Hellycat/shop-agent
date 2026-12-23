"""Подход 3: Claude Code со skill shop-support на той же локальной модели.
Инструменты магазина он вызывает командой ./shopctl."""
import json
import os
import shutil
import subprocess
from pathlib import Path

from agent.llm import API_KEY, BASE_URL, MODEL

ROOT = Path(__file__).parent.parent
READ = ["docs", "find_customer", "find_orders", "get_order", "check_refund"]
WRITE = ["refund", "issue_certificate"]

HINT = ("Ты агент поддержки магазина онлайн-курсов, тебе пишет покупатель. "
        "Инструменты магазина: ./shopctl, без аргументов — справка.")


class HarnessAgent:
    pending = stopped = None
    skill = True

    def __init__(self, shop, trace, folder):
        """folder — временная папка диалога: в ней база, состояние и настройки Claude Code."""
        self.shop, self.trace, self.folder = shop, trace, Path(folder)
        self.tokens, self.opened, self.session, self.seen = 0, [], None, 0
        self.approve = True
        self.work = self.folder / "work"
        self.work.mkdir()
        if self.skill:
            shutil.copytree(ROOT / ".claude/skills", self.work / ".claude/skills")
        launcher = self.work / "shopctl"
        launcher.write_text(f'#!/bin/sh\nSHOP_STATE="{self.folder}" exec "{ROOT}/shopctl" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)

    def ask(self, text):
        self.trace.add("user", text=text)
        self.shop.heard += "\n" + text
        state_file = self.folder / "state.json"
        state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
        state_file.write_text(json.dumps({**state, "heard": self.shop.heard}, ensure_ascii=False), encoding="utf-8")

        names = READ
        if self.approve:  # при ответе «нет» команды, которые меняют базу, не разрешаем
            names = READ + WRITE
        # ./shopctl без аргументов печатает справку, она нужна варианту без skill
        allowed = ["Bash(./shopctl)"] + [f"Bash(./shopctl {name}:*)" for name in names]
        command = ["claude", "-p", text, "--model", MODEL, "--output-format", "stream-json", "--verbose",
                   "--setting-sources", "project", "--strict-mcp-config", "--settings", '{"alwaysThinkingEnabled": false}',
                   "--tools", "Bash,Skill", "--allowedTools", "Skill(shop-support)", *allowed]
        if not self.skill:
            command += ["--append-system-prompt", HINT]
        if self.session:
            command += ["--resume", self.session]
        env = {"PATH": os.environ["PATH"], "HOME": str(self.folder), "CLAUDE_CONFIG_DIR": str(self.folder / "config"),
               "ANTHROPIC_BASE_URL": BASE_URL.removesuffix("/v1"), "ANTHROPIC_API_KEY": API_KEY,
               "ANTHROPIC_DEFAULT_HAIKU_MODEL": MODEL, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        run = subprocess.run(command, cwd=self.work, env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=180)
        result = self.read_events(run)
        self.read_log(state_file)
        self.trace.add("answer", text=result, tokens_total=self.tokens)
        return result

    def read_events(self, run):
        """Перенести вызовы, токены и ответ из вывода Claude Code в трейс."""
        answer = None
        for line in run.stdout.splitlines():
            event = json.loads(line)
            if event["type"] == "assistant":
                for part in event["message"]["content"]:
                    if part["type"] == "tool_use":
                        self.trace.add("model", tools=[part["name"]], args=part["input"])
            elif event["type"] == "result":
                usage = event["usage"]
                self.session, answer = event["session_id"], event.get("result", "")
                self.tokens += (usage["input_tokens"] + usage["cache_read_input_tokens"]
                                + usage["cache_creation_input_tokens"] + usage["output_tokens"])
                for denied in event.get("permission_denials", []):
                    self.trace.add("denied", args=denied["tool_input"])
        if answer is None:
            raise RuntimeError(f"Claude Code не ответил: {run.stderr[-300:]}")
        return answer

    def read_log(self, state_file):
        log = json.loads(state_file.read_text(encoding="utf-8")).get("log", [])
        for call in log[self.seen:]:
            self.trace.add("tool", **call)
            if "order_id" in call["args"]:
                self.opened.append(call["args"]["order_id"])
        self.seen = len(log)


class NoSkillAgent(HarnessAgent):
    """Claude Code без skill, только с подсказкой HINT."""
    skill = False
