"""Closed templates. Consume the entire sequence or request clarification."""
BODY = {'HEAD','EYE','EAR','THROAT','CHEST','STOMACH','BACK','LEG','HAND','TOOTH'}
NOUN = {'FEVER':'a fever','COUGH':'a cough','COLD':'a cold','PAIN':'pain',
        'ALLERGY':'an allergy','DIABETES':'diabetes','ITCH':'itching',
        'BREATHE-DIFFICULT':'difficulty breathing','BLEEDING':'bleeding'}
SPECIAL = {
    'YES':'Yes.', 'NO':'No.', 'HELLO':'Hello.', 'HELP':'I need help.',
    'THANK-YOU':'Thank you.', 'I DIZZY MORNING':'I feel dizzy in the morning.',
    'I DIABETES MEDICINE TAKE':'I take medicine for diabetes.',
    'I PREGNANT THREE MONTH':'I am three months pregnant.',
    'CHEST PAIN BREATHE-DIFFICULT':'I have chest pain and difficulty breathing.',
    'THROAT PAIN COLD':'I have a sore throat and a cold.',
    'EYE ITCH TODAY':'My eye itches today.',
    'LEG BLEEDING HELP':'My leg is bleeding. I need help.',
    'TOOTH PAIN NIGHT':'I have a toothache at night.',
    'I PREGNANT':'I am pregnant.', 'I DIZZY':'I feel dizzy.',
    'DOCTOR':'I need a doctor.', 'MEDICINE':'I need medicine.',
    'MEDICINE GIVE':'Please give me medicine.', 'GIVE MEDICINE':'Please give me medicine.',
    'YOU MEDICINE GIVE':'Please give me medicine.',
    'DOCTOR HELP':'Doctor, please help me.', 'HELP DOCTOR':'Doctor, please help me.',
    'HELLO DOCTOR':'Hello, doctor.', 'THANK-YOU DOCTOR':'Thank you, doctor.',
}
STATE = {'WEAK':'weak','DIZZY':'dizzy'}
PART = {'MORNING':' in the morning','NIGHT':' at night'}


def symptoms(words):
    """Noun phrases for a run of symptoms, or None when any sign does not fit."""
    if len(words)==1 and words[0] in BODY:
        return ['a problem with my '+words[0].lower()]
    items, i = [], 0
    while i<len(words):
        if words[i] in BODY and words[i+1:i+2]==['PAIN']:
            items.append({'HEAD':'a headache','TOOTH':'a toothache'}.get(words[i],words[i].lower()+' pain'))
            i += 2
        elif words[i] in NOUN:
            items.append(NOUN[words[i]])
            i += 1
        else:
            return None
    return items or None
UNITS = {'DAY':'day','WEEK':'week','MONTH':'month'}
NUMBERS = {'TWO':'two','THREE':'three'}


def meanings(tokens,cues):
    if tuple(tokens)==('VOMIT','NIGHT','TWO') and not {'NEG','QUESTION'}.intersection(cues):
        return ['I vomited twice at night.', 'I vomited on two nights.']
    return []


def build(tokens,cues=(),location=None):
    words = list(tokens)
    cues = set(cues)
    if not words or 'UNKNOWN' in words:
        return None
    if 'QUESTION' in cues:
        if 'NEG' in cues or len(words)!=3 or words[0]!='YOU':
            return None
        if words[1]=='MEDICINE' and words[2] in ('GIVE','TAKE'):
            return 'Will you '+words[2].lower()+' medicine?'
        return None
    if words==['NO']:
        return None if 'NOD' in cues else 'No.'
    if words[-1] in ('NEG','NO'):
        cues.add('NEG')
        words.pop()
    if 'NEG' in cues and 'NOD' in cues:
        return None
    # Keep the captured gloss order on screen, normalise only for matching.
    pos = 1 if words[:1]==['I'] else 0
    if len(words)>pos+1 and words[pos]=='PAIN' and words[pos+1] in BODY:
        words[pos:pos+2] = [words[pos+1],'PAIN']
    if 'PAIN' in words and location:
        if location not in BODY:
            return None
        explicit = BODY.intersection(words)
        if explicit and explicit!={location}:
            return None
        if not explicit:
            words.insert(words.index('PAIN'),location)
    key = ' '.join(words)
    if 'NEG' not in cues and key in SPECIAL:
        return SPECIAL[key]
    if words[:1]==['I']:
        words.pop(0)
    if words==['MEDICINE','ALLERGY']:
        return 'I have no medicine allergies.' if 'NEG' in cues else 'I have a medicine allergy.'
    if 'NEG' in cues:
        if words==['ALLERGY']:
            return 'I have no allergies.'
        if words==['PREGNANT']:
            return 'I am not pregnant.'
        if words==['DIZZY']:
            return 'I do not feel dizzy.'
    if 'NEG' not in cues and ' '.join(words) in SPECIAL:
        return SPECIAL[' '.join(words)]
    duration = when = part = ''
    if words and words[-1] in UNITS:
        unit = UNITS[words.pop()]
        number = NUMBERS[words.pop()] if words and words[-1] in NUMBERS else 'one'
        duration = number+' '+unit+('s' if number!='one' else '')
    elif words and words[-1] in ('TODAY','YESTERDAY'):
        when = words.pop().lower()
    elif len(words)>1 and words[-1] in PART:
        part = PART[words.pop()]
    if len(words)==1 and words[0] in STATE:
        state = STATE[words[0]]
        if 'NEG' in cues:
            return None if when or duration or part else 'I do not feel '+state+'.'
        if duration:
            return 'I have felt '+state+' for '+duration+'.'
        if when=='yesterday':
            return 'I felt '+state+' yesterday.'
        return 'I feel '+state+(' today' if when else '')+part+'.'
    items = symptoms(words)
    if not items:
        return None
    noun = ' and '.join(items)
    if 'NEG' in cues:
        if when or duration or part or len(items)>1:
            return None
        return 'I do not have '+noun+'.'
    if duration:
        return 'I have had '+noun+' for '+duration+'.'
    if when=='yesterday':
        return 'I had '+noun+' yesterday.'
    return 'I have '+noun+(' today' if when else '')+part+'.'
