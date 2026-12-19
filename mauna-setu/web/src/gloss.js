// Draft English-to-gloss rules. Fluent ISL review is needed for word order,
// non-manual markers, variants and negation. Keep the recording schema stable.
import {ANATOMY, QUESTIONS, TERMS} from './clinical-terms.js';

export const CLINICAL_SIGNS = [
  'HEAD','EYE','EAR','THROAT','CHEST','STOMACH','BACK','LEG','HAND','TOOTH',
  'PAIN','FEVER','COUGH','COLD','VOMIT','DIZZY','BLEEDING','BREATHE-DIFFICULT','WEAK','ITCH',
  'TODAY','YESTERDAY','DAY','WEEK','MONTH','TWO','THREE','MORNING','NIGHT',
  'MEDICINE','ALLERGY','DOCTOR','HOSPITAL','INJECTION','PREGNANT','DIABETES',
  'YES','NO','HELLO','THANK-YOU','HELP','I','YOU','GIVE','TAKE'];

export const VOCAB = [...CLINICAL_SIGNS, ...Object.keys(TERMS)];

const BODY = new Set([...Object.keys(ANATOMY), 'HEAD','EYE','EAR','THROAT','CHEST','STOMACH','BACK','LEG','HAND','TOOTH']);
const VERBS = new Set(['GIVE','TAKE','BREATHE','DRINK','EAT','SLEEP','REST','WALK','SIT','STAND',
  'START','STOP','CHECK','CALL','WAIT','SHOW','REPEAT','UNDERSTAND']);
const QUESTION_WORDS = new Set(Object.keys(QUESTIONS));
const DOSE = new Set(['DOSE','MILLIGRAM','MILLILITRE','GRAM','TABLET','CAPSULE','DROPS','SYRUP',
  'ONCE','TWICE','TIMES','HALF']);
const MEDICAL = new Set(['MEDICINE','PRESCRIPTION','INHALER','INJECTION']);
const SCHEDULE = new Set(['ZERO','ONE','TWO','THREE','FOUR','FIVE','SIX','SEVEN','EIGHT','NINE','TEN',
  'TODAY','YESTERDAY','LAST','NEXT','AGAIN','MINUTE','BEFORE','AFTER','EVERY','DAILY','UNTIL','SINCE','MORNING','NIGHT',
  'TOMORROW','EVENING','AFTERNOON','NOW','HOUR','DAY','WEEK','MONTH']);
// A head word follows its modifier, matching the patient-side patterns (STOMACH PAIN, MEDICINE ALLERGY).
const HEAD_FINAL = {PAIN: BODY, ALLERGY: new Set(['MEDICINE'])};

const SYNONYMS = {
  HELLO:['hello','hi','hey','namaste','namaskar'],
  'THANK-YOU':['thanks','thankyou'],
  YES:['yes','yeah','yep','correct'],
  HELP:['help'],
  I:['i','me','my','mine','myself'],
  YOU:['you','your','yours','yourself'],
  HEAD:['head'], EYE:['eye','eyes'], EAR:['ear','ears'], THROAT:['throat'], CHEST:['chest'],
  STOMACH:['stomach','tummy','belly','abdomen'], BACK:['back'], LEG:['leg','legs'],
  HAND:['hand','hands'], TOOTH:['tooth','teeth'],
  PAIN:['pain','pains','ache','aches','hurt','hurts','hurting','painful','sore'],
  FEVER:['fever'], COUGH:['cough','coughing'], COLD:['cold'],
  VOMIT:['vomit','vomiting','vomited'], DIZZY:['dizzy','dizziness','giddy'],
  BLEEDING:['bleeding','bleed','bleeds','bled'], WEAK:['weak','weakness'], ITCH:['itch','itching','itchy'],
  TODAY:['today'], YESTERDAY:['yesterday'], DAY:['day','days'], WEEK:['week','weeks'],
  MONTH:['month','months'], TWO:['two','2'], THREE:['three','3'], MORNING:['morning'], NIGHT:['night','tonight'],
  MEDICINE:['medicine','medicines','medication','medications','pill','pills','drug','drugs'],
  ALLERGY:['allergy','allergies','allergic'], DOCTOR:['doctor','doctors'], HOSPITAL:['hospital'],
  INJECTION:['injection','injections','shot'], PREGNANT:['pregnant','pregnancy'],
  DIABETES:['diabetes','diabetic'],
  GIVE:['give','gives','giving','gave'],
  TAKE:['take','takes','taking','took'],
};
const WORDS = new Map();
for (const [gloss, list] of Object.entries(SYNONYMS)) for (const w of list) WORDS.set(w, [gloss]);
for (const [w, g] of Object.entries({headache:['HEAD','PAIN'], stomachache:['STOMACH','PAIN'],
    toothache:['TOOTH','PAIN'], backache:['BACK','PAIN'], earache:['EAR','PAIN']})) WORDS.set(w, g);

const PHRASES = new Map();
for (const [label, forms] of Object.entries(TERMS)) {
  for (const form of forms) (form.includes(' ') ? PHRASES : WORDS).set(form, [label]);
}
for (const p of ['shortness of breath','short of breath','difficulty breathing','difficulty in breathing',
    'trouble breathing','hard to breathe','breathing problem','breathing problems','cannot breathe',
    'cant breathe','unable to breathe']) PHRASES.set(p, ['BREATHE-DIFFICULT']);
for (const p of ['throw up','threw up','throwing up','thrown up']) PHRASES.set(p, ['VOMIT']);
for (const p of ['thank you']) PHRASES.set(p, ['THANK-YOU']);
for (const p of ['good morning','good afternoon','good evening']) PHRASES.set(p, ['HELLO']);

const NEGATIONS = new Set(['no','not','never','cannot','cant','dont','doesnt','didnt','wont','isnt',
  'arent','wasnt','werent','havent','hasnt','hadnt','nope','without','shouldnt','mustnt','couldnt','wouldnt']);
// Unsupported qualifiers and conjunctions must remain visible as unknowns.
const STOP = new Set(['a','an','the','is','am','are','was','were','be','been','being','do','does','did',
  'have','has','had','having','can','to','of','for','any','with','this','that','these','those',
  'at','in','on','from','by','about','please','kindly','feel','feeling','feels','sir','madam']);
const AUX = new Set(['do','does','did','are','is','was','were','can','could','will','would','have','has',
  'should','shall','may','might']);

function tokens(text) {
  return text.toLowerCase().replace(/[\u2018\u2019`']/g, '').match(/\d+(?:\.\d+)?|[\p{L}\p{M}]+/gu) ?? [];
}

function sentence(raw) {
  const words = tokens(raw);
  const imperative = words[0] === 'do' && words[1] === 'not';
  let negatives = 0;
  const out = [], unknown = [];
  for (let i = 0; i < words.length;) {
    let hit = null;
    for (let n = Math.min(3, words.length - i); n >= 2 && !hit; n--) {
      const found = PHRASES.get(words.slice(i, i + n).join(' '));
      if (found) { hit = [found, n]; }
    }
    if (hit) { out.push(...hit[0]); i += hit[1]; continue; }
    const w = words[i++];
    if (WORDS.has(w)) out.push(...WORDS.get(w));
    else if (NEGATIONS.has(w)) negatives++;
    else if (!STOP.has(w)) unknown.push(w);
  }
  const questionWord = out.find(g => QUESTION_WORDS.has(g));
  const question = Boolean(questionWord) || raw.includes('?') || (!imperative && AUX.has(words[0]));
  const negated = negatives > 0;

  // Possessive and subject pronouns collapse when they sit directly before a body part.
  const cleaned = out.filter((g, i) => !((g === 'I' || g === 'YOU') && BODY.has(out[i + 1])));
  // Head-final reordering: PAIN CHEST -> CHEST PAIN, ALLERGY MEDICINE -> MEDICINE ALLERGY.
  for (let i = 0; i < cleaned.length; i++) {
    const modifiers = HEAD_FINAL[cleaned[i]];
    if (!modifiers) continue;
    let j = i + 1;
    while (j < cleaned.length && modifiers.has(cleaned[j])) j++;
    if (j > i + 1) cleaned.splice(i, j - i, ...cleaned.slice(i + 1, j), cleaned[i]);
  }
  // Subject-Object-Verb: verbs close the clause, negation follows them.
  const glosses = [...cleaned.filter(g => !VERBS.has(g)), ...cleaned.filter(g => VERBS.has(g))];
  if (negated) glosses.push('NO');
  // Keep draft labels for evaluation. Suppress playback for detected dose,
  // medication and ambiguity patterns. These rules cannot ensure clinical accuracy.
  let fallback = '';
  if (unknown.length) fallback = 'Some words are outside the vocabulary.';
  else if (!out.length && !negated) fallback = 'No matching signs.';
  else if (out.some(g => DOSE.has(g)) || out.includes('TAKE') || out.includes('GIVE') ||
           (out.some(g => MEDICAL.has(g)) && (negated || out.some(g => SCHEDULE.has(g) || VERBS.has(g))))) {
    fallback = 'Keep medication and dose instructions in the original wording.';
  } else if ((negated && raw.includes(',')) || negatives > 1 || out.filter(g => VERBS.has(g)).length > 1 ||
             out.filter(g => QUESTION_WORDS.has(g)).length > 1 || /[+<>=/%±–]|\d\s*-\s*\d/u.test(raw)) {
    fallback = 'This wording needs clarification.';
  }
  return {text: raw.trim(), glosses, question, questionWord, negated, unknown, fallback};
}

export function gloss(text) {
  // Split on sentence boundaries but never inside a decimal dose.
  const parts = String(text).split(/(?<=[?!;\n])|(?<=\.)(?!\d)/u).filter(part => /[\p{L}\p{N}]/u.test(part));
  const sentences = parts.map(sentence);
  const overflow = sentences.length > 8 || sentences.some(s => s.glosses.length > 30);
  return {
    sentences,
    glosses: sentences.flatMap(s => s.glosses),
    unknown: [...new Set(sentences.flatMap(s => s.unknown))],
    question: sentences.some(s => s.question),
    fallback: overflow ? 'Message exceeds the playback limit.' :
      !sentences.length ? 'No matching signs.' : sentences.find(s => s.fallback)?.fallback || '',
  };
}

// An empty sequence means captions only for the entire utterance, including
// multi-sentence messages. Never truncate a phrase to fit the wire limits.
export function toWire(result) {
  if (result.fallback) return {s: [], unk: []};
  return {
    s: result.sentences.map(s => ({g: s.glosses, q: s.question ? 1 : 0, n: s.negated ? 1 : 0})),
    unk: [],
  };
}

export function fromWire(items) {
  return items.map(s => ({
    glosses: s.g, question: s.q === 1, negated: s.n === 1,
    questionWord: s.g.find(g => QUESTION_WORDS.has(g)),
  }));
}
