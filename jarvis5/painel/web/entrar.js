'use strict';
const f = document.getElementById('f'), e = document.getElementById('e'), b = document.getElementById('b'), s = document.getElementById('s');
f.addEventListener('submit', async (ev) => {
  ev.preventDefault(); e.textContent = ''; b.disabled = true;
  try {
    const r = await fetch('/api/entrar', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis': '1' }, body: JSON.stringify({ senha: s.value }) });
    if (r.ok) { location.replace('/'); return; }
    e.textContent = (await r.json()).erro;
  } catch { e.textContent = 'O Jarvis não respondeu. Ele está ligado?'; }
  b.disabled = false; s.select();
});
