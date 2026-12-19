// Standalone avatar test page at /avatar.
import {mountSigner} from './panel.js';

const $ = id => document.getElementById(id);
const EXAMPLES = ['Hello, how are you?', 'Do you have pain in your head?', 'Take this medicine in the morning and at night',
  'Thank you', 'Where is the pain?', 'Drink water and sleep', 'The doctor will help you'];

const avatar = await mountSigner($('signer'), {intro: 'Type English. The avatar signs each word that has a recorded ISL sign.'});
for (const text of EXAMPLES) {
  const b = Object.assign(document.createElement('button'), {type: 'button', textContent: text});
  b.onclick = () => { $('say').value = text; avatar?.say(text); };
  $('examples').append(b);
}
avatar?.say($('say').value);
$('sayForm').onsubmit = e => {
  e.preventDefault();
  const text = $('say').value.trim();
  if (text) avatar?.say(text);
};
