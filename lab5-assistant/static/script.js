/*
 * Логика страницы: отправляет вопрос на сервер, показывает ответ,
 * хранит историю диалога и настройки в браузере (localStorage).
 */

const HISTORY_KEY = 'assistant-history';
const SETTINGS_KEY = 'assistant-settings';
const DEFAULT_MODEL = 'gemma3:1b';

const chat = document.getElementById('chat');
const form = document.getElementById('question-form');
const question = document.getElementById('question');
const sendButton = document.getElementById('send-button');
const clearButton = document.getElementById('clear-button');
const errorBox = document.getElementById('error');
const modelSelect = document.getElementById('model');
const temperature = document.getElementById('temperature');
const maxTokens = document.getElementById('max-tokens');

const settings = load(SETTINGS_KEY, {});
let dialog = load(HISTORY_KEY, []);
let isWaiting = false;

function load(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}

function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    showError('Не удалось сохранить данные в браузере. После обновления страницы они пропадут.');
  }
}

function showError(text) {
  errorBox.textContent = text;
  errorBox.hidden = false;
}

function hideError() {
  errorBox.hidden = true;
}

async function callServer(path, payload) {
  const options = payload && {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  };

  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Сервер приложения не отвечает. Запустите python server.py');
  }

  // fetch не считает коды 4xx и 5xx ошибкой, поэтому статус проверяем сами
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error ?? `Ошибка сервера, код ${response.status}`);
  }
  return data;
}

function addMessage({ role, content, note }) {
  const element = document.createElement('div');
  element.className = `message message-${role}`;
  // Ответ модели вставляется как текст, поэтому HTML внутри него не выполнится
  element.textContent = content;

  if (note) {
    const noteElement = document.createElement('small');
    noteElement.className = 'message-note';
    noteElement.textContent = note;
    element.append(noteElement);
  }

  chat.append(element);
  chat.scrollTop = chat.scrollHeight;
  return element;
}

function setWaiting(value) {
  isWaiting = value;
  sendButton.disabled = value;
  clearButton.disabled = value;
}

function describeAnswer({ tokens, truncated }, startedAt) {
  const seconds = ((Date.now() - startedAt) / 1000).toFixed(1);
  const limit = truncated ? ', ответ обрезан по длине' : '';
  return `${modelSelect.value}, ${tokens} токенов, ${seconds} с${limit}`;
}

async function sendQuestion() {
  const text = question.value.trim();
  if (!text || isWaiting) {
    return;
  }
  if (!modelSelect.value) {
    await loadModels();
    if (!modelSelect.value) {
      return;
    }
  }

  hideError();
  setWaiting(true);
  question.value = '';

  const userMessage = { role: 'user', content: text };
  const userElement = addMessage(userMessage);
  const pendingElement = addMessage({ role: 'assistant', content: 'Помощник думает...' });
  const startedAt = Date.now();

  try {
    const result = await callServer('/api/chat', {
      model: modelSelect.value,
      temperature: Number(temperature.value),
      max_tokens: Number(maxTokens.value),
      messages: [...dialog, userMessage].map(({ role, content }) => ({ role, content })),
    });
    const answer = {
      role: 'assistant',
      content: result.answer,
      note: describeAnswer(result, startedAt),
    };
    pendingElement.remove();
    addMessage(answer);
    dialog.push(userMessage, answer);
    save(HISTORY_KEY, dialog);
  } catch (error) {
    // Неудачный вопрос не попадает в историю и возвращается в поле ввода
    pendingElement.remove();
    userElement.remove();
    question.value = question.value || text;
    showError(error.message);
  } finally {
    setWaiting(false);
    question.focus();
  }
}

async function loadModels() {
  try {
    const { models } = await callServer('/api/models');
    modelSelect.replaceChildren(...models.map((name) => new Option(name, name)));

    if (!models.length) {
      showError(`В Ollama нет моделей. Выполните команду ollama pull ${DEFAULT_MODEL} и обновите страницу.`);
      return;
    }
    const preferred = [settings.model, DEFAULT_MODEL].find((name) => models.includes(name));
    modelSelect.value = preferred ?? models[0];
    hideError();
  } catch (error) {
    showError(error.message);
  }
}

function showSettings() {
  document.getElementById('temperature-value').textContent = Number(temperature.value).toFixed(1);
  document.getElementById('max-tokens-value').textContent = `до ${maxTokens.value} токенов`;
}

function updateSettings() {
  settings.temperature = temperature.value;
  settings.maxTokens = maxTokens.value;
  settings.model = modelSelect.value || settings.model;
  save(SETTINGS_KEY, settings);
  showSettings();
}

function restoreSettings() {
  temperature.value = settings.temperature ?? temperature.value;
  maxTokens.value = settings.maxTokens ?? maxTokens.value;
  showSettings();
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  sendQuestion();
});

question.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    sendQuestion();
  }
});

clearButton.addEventListener('click', () => {
  dialog = [];
  save(HISTORY_KEY, dialog);
  chat.replaceChildren();
  hideError();
});

[temperature, maxTokens, modelSelect].forEach((control) => {
  control.addEventListener('input', updateSettings);
});

restoreSettings();
dialog.forEach(addMessage);
loadModels();
