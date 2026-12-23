"""Веб-чат: uv run --group web streamlit run web.py
В каждой вкладке свой диалог и своя база."""
import streamlit as st
from openai import OpenAIError

from agent.loop import Agent
from agent.shop import RAG_FEATURES, Shop
from approaches.team import Team

MODES = {
    "Один агент": Agent,
    "Один агент с поиском (RAG)": lambda: Agent(Shop(RAG_FEATURES)),
    "Команда: координатор и помощники": Team,
}

st.set_page_config(page_title="Поддержка магазина курсов", page_icon="🎓")
state = st.session_state


def restart():
    state.agent, state.chat, state.question = MODES[state.mode](), [], None


def step(action, *args):
    """Ход агента. Ответ и шаги добавляются в чат."""
    seen = len(state.agent.trace.events)
    try:
        answer = action(*args)
    except OpenAIError as error:
        answer = f"Модель недоступна: {error}. Начните новый диалог."
    calls = [e for e in state.agent.trace.events[seen:] if e["event"] in ("tool", "confirm", "feedback", "stop")]
    state.chat.append({"role": "assistant", "text": answer, "steps": calls})


state.setdefault("mode", next(iter(MODES)))
if "agent" not in state:
    restart()

with st.sidebar:
    st.selectbox("Кто отвечает", MODES, key="mode", on_change=restart)
    st.button("Новый диалог", on_click=restart, width="stretch")
    st.metric("Токенов в диалоге", state.agent.tokens)
    st.caption(f"Трейс: {state.agent.trace.path}")
    st.caption("Пример: «Хочу вернуть деньги за A-107, почта anna.belova@example.com»")

st.title("Поддержка магазина курсов")
if state.question:  # вопрос из прошлого запуска скрипта
    text, state.question = state.question, None
    with st.spinner("Агент думает…"):
        step(state.agent.ask, text)
    st.rerun()

for message in state.chat:
    if message["role"] == "user" or message["text"]:
        with st.chat_message(message["role"]):
            st.text(message["text"])
    if message.get("steps"):
        with st.expander(f"Шаги агента: {len(message['steps'])}"):
            st.json(message["steps"], expanded=1)

if state.agent.pending:
    st.warning(state.agent.pending)
    yes, no = st.columns(2)
    for column, label, approved in ((yes, "Да", True), (no, "Нет", False)):
        if column.button(label, key=label, width="stretch"):
            with st.spinner("Выполняю…"):
                step(state.agent.decide, approved)
            st.rerun()

if text := st.chat_input("Ваш вопрос", disabled=bool(state.agent.pending)):
    state.chat.append({"role": "user", "text": text})
    state.question = text
    st.rerun()
