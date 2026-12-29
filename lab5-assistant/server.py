"""
Сервер приложения "Интеллектуальный помощник".

Отдаёт страницу из папки static и работает посредником между браузером и Ollama.
Сторонние библиотеки не нужны, запуск командой python server.py
"""

import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

HOST = "127.0.0.1"
PORT = 8000
STATIC_DIR = Path(__file__).parent / "static"

OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_TIMEOUT = 300

SYSTEM_PROMPT = (
    "Ты интеллектуальный помощник. Отвечай на русском языке, понятно и по делу. "
    "Если не знаешь ответа, честно скажи об этом."
)

MAX_BODY_SIZE = 1_000_000
# Нечётное число, чтобы обрезанный диалог начинался с вопроса пользователя
MAX_CONTEXT_MESSAGES = 21
TEMPERATURE_RANGE = (0.0, 1.0)
MAX_TOKENS_RANGE = (50, 2000)

# Ollama работает на этом же компьютере, поэтому системный прокси или VPN не используем
ollama = build_opener(ProxyHandler({}))


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def call_ollama(path, payload=None):
    """Без payload отправляет GET, с payload отправляет POST с телом в формате JSON."""
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(OLLAMA_URL + path, data=body, headers={"Content-Type": "application/json"})

    try:
        with ollama.open(request, timeout=OLLAMA_TIMEOUT) as response:
            return json.load(response)
    except HTTPError as error:
        raise ApiError(502, describe_ollama_error(error)) from error
    except TimeoutError as error:
        raise ApiError(504, "Модель слишком долго не отвечает. Попробуйте уменьшить длину ответа.") from error
    except (URLError, ConnectionError) as error:
        raise ApiError(503, "Ollama недоступна. Проверьте, что она запущена.") from error
    except ValueError as error:
        raise ApiError(502, "Ollama вернула ответ, который не удалось прочитать.") from error


def describe_ollama_error(error):
    if error.code == 404:
        return "Модель не найдена. Скачайте её командой ollama pull и обновите страницу."
    try:
        details = json.load(error)["error"]
    except (ValueError, KeyError, TypeError):
        details = f"код {error.code}"
    return f"Ollama сообщила об ошибке ({details})"


def read_number(data, name, limits, convert):
    low, high = limits
    try:
        value = convert(data[name])
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise ApiError(400, f"Параметр {name} должен быть числом.") from error
    if not low <= value <= high:
        raise ApiError(400, f"Параметр {name} должен быть от {low} до {high}.")
    return value


def read_messages(data):
    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ApiError(400, "Введите вопрос.")

    clean = []
    for message in messages[-MAX_CONTEXT_MESSAGES:]:
        role = message.get("role") if isinstance(message, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            raise ApiError(400, "Неверный формат сообщений.")
        clean.append({"role": role, "content": content})
    return clean


def list_models():
    return {"models": [model["name"] for model in call_ollama("/api/tags").get("models", [])]}


def ask_model(data):
    model = data.get("model")
    if not isinstance(model, str) or not model:
        raise ApiError(400, "Выберите модель.")

    # Модель не помнит прошлые запросы, поэтому каждый раз получает системный промпт и историю диалога.
    # Температура и длина ответа передаются внутри options, на верхнем уровне Ollama их не учитывает.
    answer = call_ollama("/api/chat", {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *read_messages(data)],
        "stream": False,
        "options": {
            "temperature": read_number(data, "temperature", TEMPERATURE_RANGE, float),
            "num_predict": read_number(data, "max_tokens", MAX_TOKENS_RANGE, int),
        },
    })

    text = answer.get("message", {}).get("content", "").strip()
    if not text:
        raise ApiError(502, "Модель вернула пустой ответ. Увеличьте длину ответа или повторите запрос.")

    return {
        "answer": text,
        "tokens": answer.get("eval_count", 0),
        # Значение length означает, что ответ упёрся в лимит токенов и оборвался
        "truncated": answer.get("done_reason") == "length",
    }


class AssistantHandler(SimpleHTTPRequestHandler):
    # В Windows тип .js берётся из реестра и бывает неверным, поэтому задаём его явно
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def do_GET(self):
        if self.path == "/api/models":
            self.respond(list_models)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/api/chat":
            self.respond(lambda: ask_model(self.read_json()))
        else:
            self.send_json(404, {"error": "Такого адреса нет."})

    def respond(self, action):
        try:
            self.send_json(200, action())
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_SIZE:
            self.close_connection = True
            raise ApiError(413, "Слишком длинный запрос.")
        try:
            data = json.loads(self.rfile.read(length))
        except ValueError as error:
            raise ApiError(400, "Тело запроса должно быть в формате JSON.") from error
        if not isinstance(data, dict):
            raise ApiError(400, "Тело запроса должно быть объектом JSON.")
        return data

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            self.log_message("Браузер закрыл соединение раньше, чем пришёл ответ")


def main():
    server = ThreadingHTTPServer((HOST, PORT), AssistantHandler)
    print(f"Помощник запущен, откройте http://{HOST}:{PORT}")
    print("Для остановки нажмите Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Сервер остановлен")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
