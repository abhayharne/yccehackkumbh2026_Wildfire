"""Fictional sign inputs for explicitly requested practice. Never model predictions."""
from .safety import word

EXAMPLES = {
    'headache': ('HEAD PAIN TWO DAY',(),None),
    'allergy': ('MEDICINE ALLERGY',('NEG',),None),
    'location': ('PAIN',(), 'STOMACH'),
    'question': ('YOU MEDICINE GIVE',('QUESTION',),None),
    'uncertain': ('UNKNOWN PAIN',(),None),
    'clarify': ('VOMIT NIGHT TWO',(),None),
    'hello': ('HELLO',(),None),
}


def sample(review,key):
    if key not in EXAMPLES:
        return None
    labels,cues,location = EXAMPLES[key]
    words = [word(label,.93) for label in labels.split()]
    if key=='uncertain':
        words[0] = word('UNKNOWN',.42,[('HEAD',.42),('CHEST',.33),('STOMACH',.20)])
    return review.start(words,cues,location,practice=True)


if __name__=='__main__':
    from .safety import Review
    review = Review()
    for key in EXAMPLES:
        draft = sample(review,key)
        print('Practice only |',key,'|',draft['text'] or draft['reason'],'|',draft['action'])
