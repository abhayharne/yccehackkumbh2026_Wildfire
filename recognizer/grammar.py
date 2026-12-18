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
}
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
    duration = when = ''
    if words and words[-1] in UNITS:
        unit = UNITS[words.pop()]
        number = NUMBERS[words.pop()] if words and words[-1] in NUMBERS else 'one'
        duration = number+' '+unit+('s' if number!='one' else '')
    elif words and words[-1] in ('TODAY','YESTERDAY'):
        when = words.pop().lower()
    if len(words)==2 and words[0] in BODY and words[1]=='PAIN':
        noun = {'HEAD':'a headache','TOOTH':'a toothache'}.get(words[0],words[0].lower()+' pain')
    elif len(words)==1 and words[0] in NOUN:
        noun = NOUN[words[0]]
    elif words==['FEVER','COUGH']:
        noun = 'a fever and a cough'
    else:
        return None
    if 'NEG' in cues:
        if when or duration or len(words)>1 and words[-1]!='PAIN':
            return None
        return 'I do not have '+noun+'.'
    if duration:
        return 'I have had '+noun+' for '+duration+'.'
    if when=='yesterday':
        return 'I had '+noun+' yesterday.'
    return 'I have '+noun+(' today' if when else '')+'.'
