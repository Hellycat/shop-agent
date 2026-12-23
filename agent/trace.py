"""Трейс: одна строка JSON на событие, один файл на диалог."""
import json
from datetime import datetime
from pathlib import Path


class Trace:
    def __init__(self, path=None):
        self.path = Path(path or f"traces/{datetime.now():%Y%m%d-%H%M%S-%f}.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.events = []

    def add(self, event, **data):
        record = {"event": event, **data}
        self.events.append(record)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
