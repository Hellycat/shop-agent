"""Прокси к Ollama для песочницы. Запускается на хосте и слушает файл-сокет.
Пропускает только запросы к моделям агента, остальной API Ollama закрыт.

python3 sandbox/proxy.py /путь/llm.sock"""
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingMixIn, UnixStreamServer

TARGET = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1").removesuffix("/v1")
PATHS = ("/v1/chat/completions", "/v1/embeddings")
MODELS = (os.environ.get("LLM_MODEL", "qwen3.6:27b"), os.environ.get("EMBED_MODEL", "bge-m3"))


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            model = json.loads(body).get("model")
        except (ValueError, AttributeError):
            model = None
        if self.path not in PATHS or model not in MODELS:
            return self.reply(403, b'{"error": "forbidden by sandbox proxy"}')
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {os.environ.get('LLM_API_KEY', 'ollama')}"}
        try:
            with urllib.request.urlopen(urllib.request.Request(TARGET + self.path, body, headers), timeout=300) as r:
                self.reply(r.status, r.read())
        except urllib.error.HTTPError as error:
            self.reply(error.code, error.read())
        except OSError as error:
            self.reply(502, json.dumps({"error": str(error)}).encode())

    def do_GET(self):
        self.reply(403, b'{"error": "forbidden by sandbox proxy"}')

    do_DELETE = do_GET

    def reply(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingMixIn, UnixStreamServer):
    daemon_threads = True


if __name__ == "__main__":
    with Server(sys.argv[1], Handler) as server:
        os.chmod(sys.argv[1], 0o666)  # в контейнере другой пользователь
        server.serve_forever()
