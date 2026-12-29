"""
Лабораторная работа 4, задание 2. Запуск цепочки промптов на локальной модели через Ollama.

Запуск командой python lab4_task2_run.py
Другую модель можно указать так: python lab4_task2_run.py gemma3:4b
"""

import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "gemma3:1b"
RESULT_FILE = Path(__file__).with_name("lab4_task2_results.md")

INSTRUCTION = "Ты копирайтер интернет-магазина. Пишешь коротко и по делу, без восклицательных знаков."

SAMPLE = (
    "Термокружка «Полюс», 450 мл. Нержавеющая сталь, двойные стенки. "
    "Держит тепло до 6 часов и холод до 12 часов. "
    "Крышка с защёлкой не даёт напитку пролиться в сумке. Вес 280 г. "
    "Мыть в посудомоечной машине нельзя. "
    "Основные покупатели это студенты и офисные сотрудники."
)

TITLE_PROMPT = """Придумай 3 заголовка для карточки товара, каждый не длиннее 8 слов.
Используй только факты из текста.

Текст: {sample}"""

DESCRIPTION_PROMPT = """Напиши описание товара для карточки под заголовком «{title}».
Объём от 60 до 90 слов. Сначала одна фраза о пользе для покупателя, потом 3 преимущества списком.
Упомяни, что кружку нельзя мыть в посудомоечной машине.
Не добавляй свойства, цены и скидки, которых нет в тексте.

Текст: {sample}"""

TITLE_SETTINGS = {"temperature": 0.7, "num_predict": 100}
DESCRIPTION_SETTINGS = {"temperature": 0.4, "num_predict": 500}
COMPARED_TEMPERATURES = (0.1, 0.5, 0.9)

ollama = build_opener(ProxyHandler({}))


def ask(model, prompt, settings):
    print(f"Жду ответ, температура {settings['temperature']}...")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": settings,
    }
    request = Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with ollama.open(request, timeout=600) as response:
            text = json.load(response)["message"]["content"].strip()
    except HTTPError as error:
        if error.code == 404:
            sys.exit(f"Модель не найдена. Выполните команду ollama pull {model}")
        sys.exit(f"Ollama вернула ошибку, код {error.code}")
    except (URLError, TimeoutError):
        sys.exit("Ollama не отвечает. Проверьте, что она запущена.")
    print(f"\n{text}\n")
    return text


def clean_title(line):
    title = line.strip(' *"')
    if title.startswith("«") and title.endswith("»") and title.count("«") == 1:
        title = title[1:-1]
    return title


def choose_title(answer):
    numbered = re.findall(r"^[\s*]*(\d+)[.)]\s*(.+)$", answer, flags=re.MULTILINE)
    titles = {number: clean_title(line) for number, line in numbered}

    while True:
        choice = input("Введите номер заголовка или вставьте его текст: ").strip()
        number = choice.rstrip(".)")
        title = titles.get(number) if number.isdigit() else clean_title(choice)
        if title:
            print(f"Выбран заголовок «{title}»\n")
            return title
        print("Такого номера нет, попробуйте ещё раз.")


def check(text):
    words = sum(any(char.isalnum() for char in word) for word in text.split())
    return {
        "words": words,
        "length": "да" if 60 <= words <= 90 else "нет",
        "dishwasher": "да" if "посудомо" in text.lower() else "нет",
        "calm": "да" if "!" not in text else "нет",
    }


def quote(text):
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines())


def build_report(model, titles, title, description, comparison):
    rows = []
    for temperature, text in comparison.items():
        result = check(text)
        rows.append(
            f"| {temperature} | {result['words']} | {result['length']} "
            f"| {result['dishwasher']} | {result['calm']} | |"
        )
    answers = "\n\n".join(
        f"### Температура {temperature}\n\n{quote(text)}" for temperature, text in comparison.items()
    )
    return f"""# Лабораторная работа 4, задание 2. Результаты запуска

Инструмент: Ollama, локальный запуск

Модель: {model}

Это бесплатная замена YandexGPT. Промпты и параметры те же, что в `lab4_task2_marketing.md`.

## Шаг 1. Заголовок

Температура {TITLE_SETTINGS['temperature']}, до {TITLE_SETTINGS['num_predict']} токенов

{quote(titles)}

Выбранный заголовок: {title}

## Шаг 2. Описание

Температура {DESCRIPTION_SETTINGS['temperature']}, до {DESCRIPTION_SETTINGS['num_predict']} токенов

{quote(description)}

## Шаг 3. Влияние температуры

{answers}

| Температура | Слов | От 60 до 90 слов | Есть про посудомойку | Без восклицаний | Выдуманные факты |
|---|---|---|---|---|---|
{chr(10).join(rows)}

## Итог

Лучшая температура:

Почему:
"""


def main():
    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL

    titles = ask(model, TITLE_PROMPT.format(sample=SAMPLE), TITLE_SETTINGS)
    title = choose_title(titles)

    prompt = DESCRIPTION_PROMPT.format(title=title, sample=SAMPLE)
    description = ask(model, prompt, DESCRIPTION_SETTINGS)
    comparison = {
        temperature: ask(model, prompt, {**DESCRIPTION_SETTINGS, "temperature": temperature})
        for temperature in COMPARED_TEMPERATURES
    }

    report = build_report(model, titles, title, description, comparison)
    RESULT_FILE.write_text(report, encoding="utf-8")
    print(f"Готово, результаты сохранены в {RESULT_FILE.name}")


if __name__ == "__main__":
    main()
