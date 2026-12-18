"""Rehearsal drill: random 3-5 sign phrases from the recorded vocabulary.

    python -m training.drill --n 10

The stage test uses input the system has not seen. Rehearse with combinations that were never part of
tuning, and keep a note of which signs fail (STAGE_RUNBOOK.md).
"""
import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# A phrase should read as something a patient might sign: start with a topic, end with a time or a verb.
GREETINGS = {'HELLO', 'THANK-YOU'}
FIRST = ['body', 'symptoms', 'medical', 'conversation']
LATER = ['symptoms', 'time', 'medical', 'conversation']


def vocabulary(path=ROOT / 'data/clinical_signs.json'):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def draw(words, rng, length=None, avoid=()):
    """One phrase of 3-5 distinct signs. Phrases listed in avoid (the 15 test prompts) are never returned."""
    avoid = {tuple(a) for a in avoid}
    # Greetings stand alone. Inside a clinical phrase they would not make sense.
    words = {k: [w for w in v if w not in GREETINGS] for k, v in words.items()}
    while True:
        n = length or rng.randint(3, 5)
        phrase = [rng.choice(words[rng.choice(FIRST)])]
        while len(phrase) < n:
            sign = rng.choice(words[rng.choice(LATER)])
            if sign not in phrase:
                phrase.append(sign)
        if tuple(phrase) not in avoid:
            return phrase


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--n', type=int, default=10)
    cli.add_argument('--seed', type=int, default=None, help='Repeatable drill')
    cli.add_argument('--length', type=int, choices=[3, 4, 5])
    args = cli.parse_args(argv)
    rng = random.Random(args.seed)
    words = vocabulary()
    tested = [p['glosses'] for p in json.loads((ROOT / 'data/phrases15.json').read_text(encoding='utf-8-sig'))]
    for i in range(1, args.n + 1):
        print(f'{i:2d}. ' + ' '.join(draw(words, rng, args.length, tested)))


if __name__ == '__main__':
    main()
