/*
 * Отправляет сообщение на сервер без перезагрузки страницы и показывает ответ.
 * Прошлые сообщения приходят из базы данных вместе со страницей.
 */

const chatBox = document.getElementById('chat-box');
const form = document.getElementById('chat-form');
const input = document.getElementById('user-input');
const sendButton = document.getElementById('send-button');
const clearButton = document.getElementById('clear-button');
const errorBox = document.getElementById('error');

function scrollToEnd() {
  chatBox.scrollTop = chatBox.scrollHeight;
}

function addMessage(role, text) {
  const element = document.createElement('div');
  element.className = `message ${role}`;
  // textContent вставляет ответ как текст, поэтому HTML внутри него не выполнится
  element.textContent = text;
  chatBox.append(element);
  scrollToEnd();
  return element;
}

function showError(text) {
  errorBox.textContent = text;
  errorBox.hidden = !text;
}

function setWaiting(isWaiting) {
  sendButton.disabled = isWaiting;
  clearButton.disabled = isWaiting;
}

async function post(path, payload) {
  let response;
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error('Сервер не отвечает. Запустите его командой py app.py');
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error ?? `Ошибка сервера, код ${response.status}`);
  }
  return data;
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || sendButton.disabled) {
    return;
  }

  showError('');
  setWaiting(true);
  input.value = '';
  const userElement = addMessage('user', message);
  const replyElement = addMessage('llm', 'Модель думает...');

  try {
    const { reply } = await post('/chat', { message });
    replyElement.textContent = reply;
    scrollToEnd();
  } catch (error) {
    userElement.remove();
    replyElement.remove();
    input.value ||= message;
    showError(error.message);
  } finally {
    setWaiting(false);
    input.focus();
  }
});

clearButton.addEventListener('click', async () => {
  try {
    await post('/clear', {});
    chatBox.replaceChildren();
    showError('');
  } catch (error) {
    showError(error.message);
  }
});

scrollToEnd();
