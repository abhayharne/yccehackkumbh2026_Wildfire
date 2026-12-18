// English lookup terms for draft glosses only. These don't change the trained
// recognizer or imply that an ISL motion clip exists. First match longest phrases.
export const ANATOMY = {
  ARM: ['arm', 'arms'], SHOULDER: ['shoulder', 'shoulders'], NECK: ['neck'],
  NOSE: ['nose'], MOUTH: ['mouth'], TONGUE: ['tongue'], JAW: ['jaw'],
  KNEE: ['knee', 'knees'], ANKLE: ['ankle', 'ankles'], FOOT: ['foot', 'feet'],
  ELBOW: ['elbow', 'elbows'], WRIST: ['wrist', 'wrists'], FINGER: ['finger', 'fingers'],
  HIP: ['hip', 'hips'], SKIN: ['skin'], HEART: ['heart'], LUNG: ['lung', 'lungs'],
  KIDNEY: ['kidney', 'kidneys'], LIVER: ['liver'], SPINE: ['spine'],
};

export const QUESTIONS = {
  WHEN: ['when'], WHERE: ['where'], WHAT: ['what'], WHICH: ['which'], WHO: ['who'],
  WHY: ['why'], HOW: ['how'], 'HOW-LONG': ['how long'], 'HOW-MANY': ['how many'],
  'HOW-MUCH': ['how much'], 'HOW-OFTEN': ['how often'],
};

export const QUANTITIES = {
  ZERO: ['zero', '0'], ONE: ['one', '1'], FOUR: ['four', '4'], FIVE: ['five', '5'],
  SIX: ['six', '6'], SEVEN: ['seven', '7'], EIGHT: ['eight', '8'], NINE: ['nine', '9'],
  TEN: ['ten', '10'], HALF: ['half'], ONCE: ['once'], TWICE: ['twice'],
  TIMES: ['times'], DAILY: ['daily', 'every day'], EVERY: ['every'],
  MILLIGRAM: ['milligram', 'milligrams', 'mg'], MILLILITRE: ['millilitre', 'millilitres', 'milliliter', 'milliliters', 'ml'],
  GRAM: ['g', 'gram', 'grams'], DOSE: ['dose', 'doses', 'dosage'],
};

export const TERMS = {
  ...ANATOMY, ...QUESTIONS, ...QUANTITIES,
  // Time and sequence
  TOMORROW: ['tomorrow'], AFTERNOON: ['afternoon'], EVENING: ['evening'],
  HOUR: ['hour', 'hours'], MINUTE: ['minute', 'minutes'], NOW: ['now'],
  BEFORE: ['before'], AFTER: ['after'], UNTIL: ['until', 'till'], SINCE: ['since'],
  AGO: ['ago'], LAST: ['last'], NEXT: ['next'], AGAIN: ['again'], ALWAYS: ['always'],
  SOMETIMES: ['sometimes'], STILL: ['still'], ALREADY: ['already'],
  BREAKFAST: ['breakfast'], LUNCH: ['lunch'], DINNER: ['dinner'], FOOD: ['food'], MEAL: ['meal', 'meals'],
  // Symptoms, measurements and history
  SWELLING: ['swelling', 'swollen'], NAUSEA: ['nausea', 'nauseous'], RASH: ['rash', 'rashes'],
  DIARRHOEA: ['diarrhoea', 'diarrhea'], CONSTIPATION: ['constipation', 'constipated'],
  TIRED: ['tired', 'tiredness', 'fatigue'], FAINT: ['faint', 'fainted', 'fainting'],
  CHILLS: ['chills'], SWEATING: ['sweating'], SNEEZE: ['sneeze', 'sneezing'],
  'RUNNY-NOSE': ['runny nose'], NUMB: ['numb', 'numbness'], BURNING: ['burning'],
  WOUND: ['wound', 'wounds'], INJURY: ['injury', 'injuries', 'injured'], FRACTURE: ['fracture', 'fractures'],
  ASTHMA: ['asthma'], INFECTION: ['infection', 'infections'], BLOOD: ['blood'],
  'BLOOD-PRESSURE': ['blood pressure', 'bp'], 'BLOOD-SUGAR': ['blood sugar', 'blood glucose'],
  'HIGH-BLOOD-PRESSURE': ['high blood pressure', 'hypertension'],
  TEMPERATURE: ['temperature'], OXYGEN: ['oxygen'], PULSE: ['pulse'], WEIGHT: ['weight'],
  LEFT: ['left'], RIGHT: ['right'], BOTH: ['both'], MILD: ['mild'], SEVERE: ['severe'],
  WORSE: ['worse'], BETTER: ['better'], HIGH: ['high'], LOW: ['low'],
  // Care and conversation
  TABLET: ['tablet', 'tablets'], CAPSULE: ['capsule', 'capsules'], SYRUP: ['syrup'],
  DROPS: ['drop', 'drops'], PRESCRIPTION: ['prescription'], INHALER: ['inhaler'],
  WATER: ['water'], NURSE: ['nurse'], PATIENT: ['patient'], PHARMACY: ['pharmacy'],
  AMBULANCE: ['ambulance'], EMERGENCY: ['emergency'], APPOINTMENT: ['appointment'],
  REPORT: ['report', 'reports'], TEST: ['test', 'tests'], 'X-RAY': ['x ray', 'xray'],
  SCAN: ['scan'], SURGERY: ['surgery', 'operation'], BANDAGE: ['bandage'],
  BREATHE: ['breathe', 'breathing'], DRINK: ['drink', 'drinking', 'drank'],
  EAT: ['eat', 'eating', 'ate', 'eaten'], SLEEP: ['sleep', 'sleeping', 'slept'],
  REST: ['rest', 'resting'], WALK: ['walk', 'walking'], SIT: ['sit', 'sitting'],
  STAND: ['stand', 'standing'], START: ['start', 'started', 'begin', 'began'],
  STOP: ['stop', 'stopped'], CHECK: ['check', 'checked'], CALL: ['call', 'called'],
  WAIT: ['wait'], SHOW: ['show'], REPEAT: ['repeat'], UNDERSTAND: ['understand'],
};
