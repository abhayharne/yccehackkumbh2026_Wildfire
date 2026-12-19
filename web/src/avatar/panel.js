// Avatar panel: 3D signer, the gloss being signed and playback controls.
import {createAvatar} from './avatar.js';

function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids);
  return node;
}

export async function mountSigner(section, {title = 'Sign avatar', intro = ''} = {}) {
  const canvas = el('canvas', {className: 'avatarCanvas', ariaLabel: '3D avatar signing in Indian Sign Language'});
  canvas.setAttribute('role', 'img');
  const chips = el('div', {className: 'chips'});
  chips.setAttribute('aria-live', 'polite');
  const note = el('small', {className: 'signNote'});
  const replay = el('button', {type: 'button', textContent: 'Replay', disabled: true});
  const speed = el('select', {ariaLabel: 'Signing speed'},
    ...[['0.6', 'Slow'], ['0.8', 'Relaxed'], ['1', 'Natural'], ['1.25', 'Fast']].map(([value, text]) => el('option', {value, textContent: text})));
  speed.value = '0.8';
  const quick = el('div', {className: 'quick'});
  const body = el('div', {className: 'signerBody'},
    el('h2', {textContent: title}), el('p', {textContent: intro}), chips, quick,
    el('div', {className: 'signerTools'}, replay, speed), note);
  section.replaceChildren(canvas, body);

  let avatar;
  try {
    avatar = await createAvatar(canvas, {onState: show});
  } catch (err) {
    note.textContent = String(err.message || err).includes('library') ? err.message :
      'The 3D avatar could not start in this browser (WebGL unavailable).';
    return null;
  }
  for (const gloss of ['HELLO', 'HOW-ARE-YOU', 'THANK-YOU', 'PAIN', 'HEAD', 'MEDICINE', 'DOCTOR', 'HELP', 'YES', 'NO', 'WATER', 'TODAY']) {
    if (!avatar.has(gloss)) continue;
    const word = gloss.toLowerCase().replaceAll('-', ' ');
    quick.append(el('button', {type: 'button', textContent: word, title: `Show the sign for ${word}`,
      onclick: () => avatar.play([{gloss, word}])}));
  }
  avatar.setSpeed(Number(speed.value));
  speed.onchange = () => avatar.setSpeed(Number(speed.value));
  replay.onclick = () => avatar.replay();
  note.textContent = `${avatar.count} signs from recorded ISL clips. Drag to turn.`;

  function show({tokens, index, loading}) {
    replay.disabled = !tokens.length;
    chips.replaceChildren(...tokens.map((t, i) => {
      const chip = el('span', {className: 'chip' + (t.gloss ? '' : ' missing') + (i === index ? ' now' : ''),
        textContent: t.gloss || t.word});
      chip.title = t.gloss ? `Sign: ${t.gloss}` : 'No sign in the library yet; shown as text';
      return chip;
    }));
    const missing = tokens.filter(t => !t.gloss).map(t => t.word);
    note.textContent = loading ? 'Loading signs…' : missing.length ?
      `Not in the sign library (shown as text): ${missing.join(', ')}` :
      `${avatar.count} signs from recorded ISL clips. Drag to turn.`;
  }
  return avatar;
}
