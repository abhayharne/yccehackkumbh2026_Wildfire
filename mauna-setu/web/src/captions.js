// Patient-side captions (Step 8): large high-contrast live text, a short history, an attention flash
// for deaf users when the doctor starts speaking, and user-controlled size and colours.
import {now} from './latency.js';

const $ = id => document.getElementById(id);
const SIZES = [28, 34, 40, 48, 58, 70];
const FLASH_GAP = 2500;          // never flash more than once per 2.5 s
const HOLD_AFTER_FINAL = 9000;

function remember(key, value) { try { localStorage.setItem('mauna.' + key, value); } catch { /* private mode */ } }
function recall(key, fallback) { try { return localStorage.getItem('mauna.' + key) ?? fallback; } catch { return fallback; } }

export function setupCaptions({onPainted}) {
  const dock = $('captionDock'), live = $('liveCaption'), log = $('captionLog');
  let u = -1, item = null, hide, lastFlash = -Infinity, size = Number(recall('capSize', 2));
  if (!(size >= 0 && size < SIZES.length)) size = 2;

  function applySize() {
    dock.style.setProperty('--cap-size', SIZES[size] + 'px');
    $('capSmaller').disabled = size === 0;
    $('capLarger').disabled = size === SIZES.length - 1;
    remember('capSize', size);
  }
  function applyTheme(value) {
    dock.dataset.theme = value === 'white' ? 'white' : 'yellow';
    $('capTheme').value = dock.dataset.theme;
    remember('capTheme', dock.dataset.theme);
  }
  function attention() {
    if (!$('flashAlert').checked || performance.now() - lastFlash < FLASH_GAP) return;
    lastFlash = performance.now();
    document.body.classList.add('attention');
    setTimeout(() => document.body.classList.remove('attention'), 1000);
    navigator.vibrate?.(150);
  }
  function placeholder() {
    live.textContent = '';
    dock.dataset.empty = 'true';
  }

  $('capSmaller').onclick = () => { size--; applySize(); };
  $('capLarger').onclick = () => { size++; applySize(); };
  $('capTheme').onchange = e => applyTheme(e.target.value);
  applySize();
  applyTheme(recall('capTheme', 'yellow'));
  placeholder();

  return {
    receive(packet) {
      clearTimeout(hide);
      if (packet.u !== u) {
        u = packet.u;
        attention();
        item = document.createElement('li');
        item.className = 'live';
        log.prepend(item);
        while (log.children.length > 8) log.lastChild.remove();
      }
      const text = !packet.final ? 'Draft · ' + packet.text :
        packet.typed ? packet.text + '  (typed)' : packet.text;
      live.textContent = text;
      item.textContent = text;
      dock.dataset.empty = text ? 'false' : 'true';
      if (packet.final) {
        item.classList.remove('live');
        hide = setTimeout(placeholder, HOLD_AFTER_FINAL);
      }
      // The timestamp is taken just before the browser paints the new caption text.
      requestAnimationFrame(() => onPainted(packet, now()));
    },
    reset() {
      clearTimeout(hide);
      u = -1;
      item = null;
      log.replaceChildren();
      placeholder();
    },
  };
}
