// DKubeX theme contract: localStorage['dkubex-ui-theme'], defaulting to dark.
(function () {
  var t = 'dark';
  try { t = localStorage.getItem('dkubex-ui-theme') || 'dark'; } catch (e) {}
  document.documentElement.setAttribute('data-theme', t);
})();

const BASE = '__BASE__';
const userEl = document.getElementById('user');
const currentUser = userEl ? userEl.dataset.user : '';

let authenticated = null;  // null = unknown, true/false = API answered

if (currentUser) userEl.textContent = currentUser;

async function api(path, opts) {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (res.status === 401) {
    authenticated = false;
    showStatus('Not authenticated — open this app from the DKubeX workspace.');
    return null;
  }
  authenticated = true;
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}

async function load() {
  const todos = await api('/api/todos');
  if (todos === null) return;
  render(todos);
}

async function addTodo(e) {
  e.preventDefault();
  const input = document.getElementById('todo-input');
  const text = input.value.trim();
  if (!text) return;
  const todo = await api('/api/todos', { method: 'POST', body: JSON.stringify({ text }) });
  if (todo === null) return;
  input.value = '';
  await load();
}

async function toggle(id) {
  await api(`/api/todos/${id}/toggle`, { method: 'POST' });
  await load();
}

async function remove(id) {
  await api(`/api/todos/${id}`, { method: 'DELETE' });
  await load();
}

function render(todos) {
  const ul = document.getElementById('todo-list');
  ul.innerHTML = '';
  for (const t of todos) {
    const li = document.createElement('li');
    li.className = t.done ? 'done' : '';

    const label = document.createElement('label');
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.checked = t.done;
    cb.onchange = () => toggle(t.id);
    const span = document.createElement('span');
    span.textContent = t.text;
    label.append(cb, span);

    const del = document.createElement('button');
    del.className = 'delete';
    del.textContent = '✕';
    del.title = 'Delete';
    del.onclick = () => remove(t.id);

    li.append(label, del);
    ul.append(li);
  }
  const form = document.getElementById('todo-form');
  if (form) form.classList.toggle('hidden', authenticated === false);
}

function showStatus(msg) {
  document.getElementById('status').textContent = msg;
}

document.getElementById('todo-form').addEventListener('submit', addTodo);
load().catch((e) => showStatus('Error: ' + e.message));
