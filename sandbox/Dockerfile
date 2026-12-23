FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.21 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY agent agent
COPY approaches approaches
COPY eval/*.py eval/cases.jsonl eval/
COPY sandbox/check.py sandbox/
COPY shop shop
COPY chat.py ./
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LLM_SOCKET=/run/llm/llm.sock
USER 65534:65534
CMD ["python", "chat.py"]
