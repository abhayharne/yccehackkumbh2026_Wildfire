"""Optional local rewrite guard. No provider or external transmission by default."""
import time

# Exact, reviewed pairs only. No new claims, negation changes or extra quantities.
ALLOWED = {
    'I have a headache.': {'My head hurts.'},
    'I have a toothache.': {'My tooth hurts.'},
    'I have had a headache for two days.': {'My head has hurt for two days.'},
}


def grounded(template, candidate):
    return isinstance(candidate,str) and (candidate==template or candidate in ALLOWED.get(template,()))


def polish(template, score, rewrite=None):
    if not rewrite or not template or score<.80 or template not in ALLOWED:
        return template
    start = time.monotonic()
    try:
        candidate = rewrite(template)
    except Exception:
        return template
    if time.monotonic()-start>=.30 or not grounded(template,candidate):
        return template
    return candidate
