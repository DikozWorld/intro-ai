"""
Слой Model. Хранит историю чата в базе данных и общается с языковой моделью.
Ничего не знает о страницах и адресах, этим занимаются View и Controller.
"""

import re
from pathlib import Path

import requests
from flask_sqlalchemy import SQLAlchemy

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "gemma3:1b"
OLLAMA_TIMEOUT = 300
PROMPT_FILE = Path(__file__).parent / "prompts" / "prompt_1.txt"

db = SQLAlchemy()


class ChatHistory(db.Model):
    """Одна строка таблицы это вопрос пользователя и ответ модели на него."""

    id = db.Column(db.Integer, primary_key=True)
    user_message = db.Column(db.Text, nullable=False)
    llm_reply = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, server_default=db.func.now())

    @classmethod
    def get_all(cls):
        return db.session.scalars(db.select(cls).order_by(cls.id)).all()

    @classmethod
    def get_last(cls, count):
        entries = db.session.scalars(db.select(cls).order_by(cls.id.desc()).limit(count)).all()
        return entries[::-1]

    @classmethod
    def add(cls, user_message, llm_reply):
        db.session.add(cls(user_message=user_message, llm_reply=llm_reply))
        db.session.commit()

    @classmethod
    def clear(cls):
        db.session.execute(db.delete(cls))
        db.session.commit()


class LLMError(Exception):
    """Ошибка с текстом, который можно показать пользователю."""


class LLMService:
    """Формирует промпт, отправляет его в Ollama и проверяет ответ."""

    def __init__(self, prompt_file, model, temperature=0.5, max_tokens=1024):
        self.sys_prompt = Path(prompt_file).read_text(encoding="utf-8").strip()
        self.model = model
        self.options = {"temperature": temperature, "num_predict": max_tokens}
        self.client = requests.Session()
        # Ollama работает на этом же компьютере, системный прокси или VPN не нужен
        self.client.trust_env = False

    def chat(self, message, history=()):
        payload = {
            "model": self.model,
            "messages": self._build_messages(message, history),
            "options": self.options,
            "stream": False,
        }
        try:
            response = self.client.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
            if response.status_code == 404:
                raise LLMError(f"Модель не найдена. Выполните команду ollama pull {self.model}")
            response.raise_for_status()
            reply = self._clean(response.json()["message"]["content"])
        except requests.ConnectionError as error:
            raise LLMError("Ollama недоступна. Проверьте, что она запущена.") from error
        except requests.Timeout as error:
            raise LLMError("Модель слишком долго не отвечает. Попробуйте ещё раз.") from error
        except (requests.RequestException, KeyError, TypeError) as error:
            raise LLMError("Ollama вернула ошибку. Попробуйте ещё раз.") from error

        if not reply:
            raise LLMError("Модель вернула пустой ответ. Попробуйте переформулировать вопрос.")
        return reply

    def _build_messages(self, message, history):
        # Модель не помнит прошлые запросы, поэтому историю диалога передаём каждый раз
        messages = [{"role": "system", "content": self.sys_prompt}]
        for entry in history:
            messages.append({"role": "user", "content": entry.user_message})
            messages.append({"role": "assistant", "content": entry.llm_reply})
        messages.append({"role": "user", "content": message})
        return messages

    @staticmethod
    def _clean(text):
        """Убирает разметку Markdown, потому что страница показывает обычный текст."""
        text = re.sub(r"(?<!\w)\*\*(\S.*?)\*\*(?!\w)", r"\1", text)
        text = re.sub(r"^(\s*)\*\s+", r"\1- ", text, flags=re.MULTILINE)
        text = re.sub(r"^#{2,6}\s+", "", text, flags=re.MULTILINE)
        return text.strip()


llm_service = LLMService(PROMPT_FILE, OLLAMA_MODEL)
