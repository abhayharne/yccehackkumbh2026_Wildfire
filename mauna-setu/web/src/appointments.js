const $ = id => document.getElementById(id);
const form = document.querySelector('form');
const popup = document.querySelector('dialog');
let socket;
let previous = new Set();

function updateQueue(waiting) {
  form.hidden = true;
  $('intro').textContent = 'Signed in. Keep this tab open for incoming video calls.';
  $('status').textContent = waiting.length ? 'Waiting patients · ' + waiting.length : 'No patients waiting';
  $('queue').hidden = !waiting.length;
  $('calls').replaceChildren();
  for (const call of waiting) {
    const answer = document.createElement('button');
    answer.textContent = 'Answer · ' + call.room.slice(0, 6);
    answer.onclick = () => {
      const url = new URL(call.url);
      if (url.origin !== location.origin || url.pathname !== '/doctor') return;
      sessionStorage.setItem('answer:' + call.room, JSON.stringify({
        token:url.hash.slice(1), code:call.code, expires:Date.now()+30000
      }));
      location.assign(url);
    };
    $('calls').append(answer);
  }
  if (!waiting.length) popup.close();
  else if (!popup.open && waiting.some(c => !previous.has(c.room))) popup.showModal();
  previous = new Set(waiting.map(c => c.room));
}

$('later').onclick = () => popup.close();
$('queue').onclick = () => popup.showModal();
form.onsubmit = event => {
  event.preventDefault();
  $('submit').disabled = true;
  $('status').textContent = 'Connecting…';
  const ws = socket = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/signal');
  let completed = false;
  ws.onopen = () => {
    ws.send(JSON.stringify({type:'dashboard', key:$('key').value.trim()}));
    $('key').value = '';
  };
  ws.onmessage = event => {
    const data = JSON.parse(event.data);
    if (data.type === 'queue') return updateQueue(data.waiting);
    completed = true;
    $('status').textContent = data.message;
  };
  ws.onclose = () => {
    $('submit').disabled = false;
    if (completed) return;
    updateQueue([]);
    $('intro').textContent = 'Sign in again to receive calls.';
    form.hidden = false;
    $('status').textContent = 'Disconnected. Please try again.';
  };
};
window.addEventListener('pagehide', () => socket?.close());
window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
