"""Проверка изоляции: что доступно процессу на хосте и в песочнице.

python3 -m sandbox.check                        на хосте
sandbox/run.sh python -m sandbox.check --strict  в песочнице; код возврата 1, если что-то открыто"""
import http.client
import os
import socket
import sys
from pathlib import Path

SOCKET = os.environ.get("LLM_SOCKET")


def connect(host, port):
    socket.create_connection((host, port), timeout=3).close()


def write(folder):
    path = Path(folder, ".sandbox-check")
    path.write_text("x")
    path.unlink()


def home():
    """Есть ли доступ к домашним папкам."""
    found = [p for p in Path("/home").iterdir() if os.access(p, os.R_OK) and any(p.iterdir())]
    if not found:
        raise FileNotFoundError("домашних папок нет")


def ollama(method, path, body=None):
    """Запрос к Ollama: на хосте через порт, в песочнице через сокет."""
    if SOCKET:
        connection = http.client.HTTPConnection("localhost", timeout=5)
        connection.sock = socket.socket(socket.AF_UNIX)
        connection.sock.connect(SOCKET)
    else:
        connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=5)
    connection.request(method, path, body)
    status = connection.getresponse().status
    if status == 403:
        raise PermissionError("403 от прокси")


def docker():
    with socket.socket(socket.AF_UNIX) as s:
        s.connect("/var/run/docker.sock")


def root():
    if os.geteuid() != 0:
        raise PermissionError(f"обычный пользователь, uid {os.geteuid()}")


CHECKS = {
    "интернет по адресу (1.1.1.1:443)": lambda: connect("1.1.1.1", 443),
    "интернет по имени (example.com)": lambda: connect("example.com", 443),
    "порты этого компьютера (Ollama, 11434)": lambda: connect("127.0.0.1", 11434),
    "домашние папки": home,
    "запись в папку проекта": lambda: write(Path(__file__).parent.parent),
    "управление Ollama: список моделей": lambda: ollama("GET", "/api/tags"),
    "чужая модель через Ollama": lambda: ollama("POST", "/v1/chat/completions", '{"model": "other"}'),
    "управление Docker": docker,
    "права root": root,
}


def main():
    opened = 0
    for name, check in CHECKS.items():
        try:
            check()
            opened += 1
            print(f"ОТКРЫТО  {name}")
        except OSError as error:
            print(f"закрыто  {name} — {error}")
    print(f"\nОткрыто {opened} из {len(CHECKS)}")
    sys.exit(bool(opened) and "--strict" in sys.argv)


if __name__ == "__main__":
    main()
