// English text -> ISL gloss sequence for the signing avatar.
// A small rule-based pass: phrases first, then synonyms and simple word endings.
// ISL drops articles and copulas and puts question words last ("where is the pain" -> PAIN WHERE).

const DROP = new Set(('a an the is am are was were be been being to of do does did will shall would ' +
  'should can could may might must just very so and or but that this there at in on for with from by').split(' '));

// Common clinical and conversational words mapped onto glosses in the library.
const SYNONYMS = {
  HI: ['HELLO'], HEY: ['HELLO'], NAMASTE: ['HELLO'], THANKS: ['THANK-YOU'],
  ME: ['I'], MY: ['I'], MINE: ['I'], YOUR: ['YOU'], YOURS: ['YOU'], YOURSELF: ['YOU'],
  HEADACHE: ['HEAD', 'PAIN'], STOMACHACHE: ['STOMACH', 'PAIN'], TOOTHACHE: ['TOOTH', 'PAIN'],
  BACKACHE: ['BACK', 'PAIN'], ACHE: ['PAIN'], HURT: ['PAIN'], HURTS: ['PAIN'], SORE: ['PAIN'],
  TABLET: ['MEDICINE'], TABLETS: ['MEDICINE'], PILL: ['MEDICINE'], PILLS: ['MEDICINE'],
  MEDICATION: ['MEDICINE'], DRUG: ['MEDICINE'], DOSE: ['MEDICINE'],
  DR: ['DOCTOR'], PHYSICIAN: ['DOCTOR'], NURSE: ['DOCTOR'], CLINIC: ['HOSPITAL'],
  TEMPERATURE: ['FEVER'], OK: ['FINE'], OKAY: ['FINE'], ALRIGHT: ['FINE'], WELL: ['FINE'],
  SMALL: ['LITTLE'], LARGE: ['BIG'], MUM: ['MOTHER'], MOM: ['MOTHER'], DAD: ['FATHER'],
  KID: ['CHILD'], KIDS: ['CHILD'], CHILDREN: ['CHILD'], EVERYTHING: ['ALL'],
  TONIGHT: ['TODAY', 'NIGHT'], DAILY: ['DAY'], EVERYDAY: ['DAY'], HOURS: ['HOUR'],
  BREATH: ['BREATHE'], BREATHING: ['BREATHE'], EATING: ['EAT'], ATE: ['EAT'], FOODS: ['FOOD'],
  DRANK: ['DRINK'], DRINKING: ['DRINK'], SLEPT: ['SLEEP'], WENT: ['GO'], GOING: ['GO'],
  GAVE: ['GIVE'], GOT: ['GET'], FELT: ['FEEL'], FEELING: ['FEEL'], NOPE: ['NO'], NOT: ['NO'],
  YEAH: ['YES'], YEP: ['YES'], PAINFUL: ['PAIN'], SWOLLEN: ['SWELLING'], SICK: ['WEAK'], TIRED: ['WEAK'],
  WASH: ['WASHHANDS'], TOILET: ['BATHROOM'], WAITING: ['WAIT'], SLOWLY: ['SLOW'],
};

// Multi-word phrases that have a single sign. Longest first.
const PHRASES = [
  ['how are you', 'HOW-ARE-YOU'], ['thank you', 'THANK-YOU'], ['good morning', 'GOOD-MORNING'],
  ['good afternoon', 'GOOD-AFTERNOON'], ['good evening', 'GOOD-EVENING'], ['good night', 'GOOD-NIGHT'],
];

const WH = new Set(['WHAT', 'WHERE', 'WHEN', 'WHO', 'WHY', 'HOW', 'WHICH']);

function variants(word) {
  // Plural and tense endings (words are upper case here), tried after the exact word.
  const w = word, out = [w];
  if (w.endsWith('IES')) out.push(w.slice(0, -3) + 'Y');
  if (w.endsWith('ES')) out.push(w.slice(0, -2));
  if (w.endsWith('S') && !w.endsWith('SS')) out.push(w.slice(0, -1));
  if (w.endsWith('ING')) out.push(w.slice(0, -3), w.slice(0, -3) + 'E', w.slice(0, -4));
  if (w.endsWith('ED')) out.push(w.slice(0, -2), w.slice(0, -1), w.slice(0, -3));
  return out;
}

// Library keys are hyphenated; some public labels are joined (GOODMORNING).
function lookup(gloss, has) {
  if (has(gloss)) return gloss;
  const joined = gloss.replaceAll('-', '');
  return has(joined) ? joined : null;
}

/**
 * @param {string} text     English sentence
 * @param {(g:string)=>boolean} has  whether the sign library holds a gloss
 * @returns {{gloss:string|null, word:string}[]}  gloss null means "no sign; show the word"
 */
export function toGloss(text, has) {
  // Each sentence is glossed on its own so question words move within their sentence.
  return (text.match(/[^.!?]+[.!?]*/g) || []).flatMap(part => sentence(part, has));
}

function sentence(text, has) {
  let s = ' ' + text.toLowerCase().replace(/[’']/g, '').replace(/[^a-z0-9?\s-]/g, ' ') + ' ';
  const question = s.includes('?');
  s = s.replace(/\?/g, ' ');
  const marks = [];
  for (const [phrase, gloss] of PHRASES) {
    s = s.replaceAll(' ' + phrase + ' ', () => { marks.push(gloss); return ` @${marks.length - 1} `; });
  }
  const out = [];
  for (const raw of s.split(/\s+/).filter(Boolean)) {
    if (raw.startsWith('@')) {
      const g = marks[Number(raw.slice(1))];
      out.push({gloss: lookup(g, has), word: g.toLowerCase().replaceAll('-', ' ')});
      continue;
    }
    if (DROP.has(raw)) continue;
    const word = raw.toUpperCase();
    let found = null;
    for (const v of variants(word)) {
      const direct = lookup(v, has);
      if (direct) { found = [direct]; break; }
      const syn = SYNONYMS[v];
      if (syn && syn.every(g => lookup(g, has))) { found = syn.map(g => lookup(g, has)); break; }
    }
    if (found) for (const g of found) out.push({gloss: g, word: raw});
    else out.push({gloss: null, word: raw});
  }
  // ISL places question words at the end of the sentence.
  if (question) {
    const wh = out.filter(t => t.gloss && WH.has(t.gloss));
    if (wh.length) return [...out.filter(t => !wh.includes(t)), ...wh];
  }
  return out;
}
