"""
Слой Controller. Принимает запросы браузера, обращается к Model и отдаёт результат во View.
Запуск командой py app.py
"""

from flask import Flask, jsonify, render_template, request

from models import ChatHistory, LLMError, db, llm_service

MAX_MESSAGE_LENGTH = 4000
CONTEXT_SIZE = 10

app = Flask(__name__)
# Файл базы появится в папке instance
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///site.db"
db.init_app(app)

with app.app_context():
    db.create_all()


@app.get("/")
def home():
    return render_template(
        "index.html",
        chat_history=ChatHistory.get_all(),
        max_length=MAX_MESSAGE_LENGTH,
    )


@app.post("/chat")
def chat():
    data = request.get_json(silent=True)
    message = data.get("message") if isinstance(data, dict) else None
    if not isinstance(message, str) or not message.strip():
        return jsonify(error="Введите сообщение."), 400
    if len(message) > MAX_MESSAGE_LENGTH:
        return jsonify(error=f"Сообщение длиннее {MAX_MESSAGE_LENGTH} символов."), 400

    message = message.strip()
    try:
        reply = llm_service.chat(message, ChatHistory.get_last(CONTEXT_SIZE))
    except LLMError as error:
        # Неудачный запрос в историю не попадает
        return jsonify(error=str(error)), 503

    ChatHistory.add(message, reply)
    return jsonify(reply=reply)


@app.post("/clear")
def clear():
    ChatHistory.clear()
    return "", 204


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
