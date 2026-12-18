// English -> ISL gloss for the doctor's speech (Step 9).
// The closed vocabulary is the 45 signs listed in data/clinical_signs.json. Words outside it are
// reported as `unknown` so the doctor can rephrase. These rules are an engineering starting point:
// real ISL word order and regional variants need review by fluent signers.

export const VOCAB = [
  'HEAD','EYE','EAR','THROAT','CHEST','STOMACH','BACK','LEG','HAND','TOOTH',
  'PAIN','FEVER','COUGH','COLD','VOMIT','DIZZY','BLEEDING','BREATHE-DIFFICULT','WEAK','ITCH',
  'TODAY','YESTERDAY','DAY','WEEK','MONTH','TWO','THREE','MORNING','NIGHT',
  'MEDICINE','ALLERGY','DOCTOR','HOSPITAL','INJECTION','PREGNANT','DIABETES',
  'YES','NO','HELLO','THANK-YOU','HELP','I','YOU','GIVE','TAKE'];

const BODY = new Set(['HEAD','EYE','EAR','THROAT','CHEST','STOMACH','BACK','LEG','HAND','TOOTH']);
const VERBS = new Set(['GIVE','TAKE']);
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
  MEDICINE:['medicine','medicines','medication','medications','tablet','tablets','pill','pills','drug','drugs'],
  ALLERGY:['allergy','allergies','allergic'], DOCTOR:['doctor','doctors'], HOSPITAL:['hospital'],
  INJECTION:['injection','injections','shot'], PREGNANT:['pregnant','pregnancy'],
  DIABETES:['diabetes','diabetic'],
  GIVE:['give','gives','giving','gave','prescribe','prescribed'],
  TAKE:['take','takes','taking','took'],
};
const WORDS = new Map();
for (const [gloss, list] of Object.entries(SYNONYMS)) for (const w of list) WORDS.set(w, [gloss]);
for (const [w, g] of Object.entries({headache:['HEAD','PAIN'], stomachache:['STOMACH','PAIN'],
    toothache:['TOOTH','PAIN'], backache:['BACK','PAIN'], earache:['EAR','PAIN']})) WORDS.set(w, g);

const PHRASES = new Map();
for (const p of ['shortness of breath','short of breath','difficulty breathing','difficulty in breathing',
    'trouble breathing','hard to breathe','breathing problem','breathing problems','cannot breathe',
    'cant breathe','unable to breathe']) PHRASES.set(p, ['BREATHE-DIFFICULT']);
for (const p of ['throw up','threw up','throwing up','thrown up']) PHRASES.set(p, ['VOMIT']);
for (const p of ['thank you']) PHRASES.set(p, ['THANK-YOU']);
for (const p of ['good morning','good afternoon','good evening']) PHRASES.set(p, ['HELLO']);

const NEGATIONS = new Set(['no','not','never','cannot','cant','dont','doesnt','didnt','wont','isnt',
  'arent','wasnt','werent','havent','hasnt','hadnt','nope','without']);
const STOP = new Set(['a','an','the','is','am','are','was','were','be','been','being','do','does','did',
  'have','has','had','having','will','would','shall','should','can','could','may','might','must','to',
  'of','for','any','some','with','and','or','this','that','these','those','it','its','there','their',
  'they','he','she','we','us','at','in','on','from','by','about','as','if','then','than','so','just',
  'also','please','kindly','now','ago','since','ever','how','what','when','where','which','who','whom',
  'whose','why','feel','feeling','feels','get','got','getting','tell','let','know','need','needs','want',
  'much','many','more','again','very','really','still','last','okay','ok','alright','well','sir','madam']);
const WH = new Set(['how','what','when','where','which','who','whom','whose','why']);
const AUX = new Set(['do','does','did','are','is','was','were','can','could','will','would','have','has',
  'should','shall','may','might']);

function tokens(text) {
  return text.toLowerCase().replace(/[\u2018\u2019`']/g, '').match(/[\p{L}\p{N}]+/gu) ?? [];
}

function sentence(raw) {
  const words = tokens(raw);
  const question = raw.includes('?') || (words.length > 0 && (AUX.has(words[0]) || WH.has(words[0])));
  let negated = false;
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
    else if (NEGATIONS.has(w)) negated = true;
    else if (!STOP.has(w)) unknown.push(w);
  }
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
  const ordered = [...cleaned.filter(g => !VERBS.has(g)), ...cleaned.filter(g => VERBS.has(g))];
  const glosses = ordered.filter((g, i) => g !== ordered[i - 1]);
  if (negated) glosses.push('NO');
  return {text: raw.trim(), glosses, question, negated, unknown};
}

export function gloss(text) {
  const parts = String(text).match(/[^.?!;\n]+[.?!;]*/g) ?? [];
  const sentences = parts.map(sentence).filter(s => s.glosses.length || s.unknown.length);
  return {
    sentences,
    glosses: sentences.flatMap(s => s.glosses),
    unknown: [...new Set(sentences.flatMap(s => s.unknown))],
    question: sentences.some(s => s.question),
  };
}

// Compact form for the data channel.
export function toWire(result) {
  return {
    s: result.sentences.slice(0, 8).map(s => ({g: s.glosses.slice(0, 30), q: s.question ? 1 : 0, n: s.negated ? 1 : 0})),
    unk: result.unknown.slice(0, 20).map(w => w.slice(0, 32)),
  };
}

export function fromWire(items) {
  return items.map(s => ({glosses: s.g, question: s.q === 1, negated: s.n === 1}));
}
