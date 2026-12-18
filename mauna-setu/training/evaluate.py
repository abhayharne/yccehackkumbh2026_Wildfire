"""Reproducible evaluation. One command writes EVAL_REPORT.md from whatever data and model exist.

    python -m training.evaluate --all

Every section is either computed from real files or says exactly why it was not. Nothing is estimated,
and a synthetic test model is refused unless --allow-synthetic is given (the report is then bannered).
"""
import argparse
import csv
import datetime
import functools
import json
import math
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

from recognizer.nonmanual import CueDetector
from recognizer.normalize import check, normalize
from recognizer.safety import Review, word
from training.stitch import rest_row, stitch
from training.train import CLASSES, DATA, ROOT, SPLITS, examples

TARGETS = {'p2d_machine': 1500, 'p2d_tts': 1500, 'd2p_caption': 1200, 'd2p_signs': 1200}
CUES = {'': set(), 'Head shake': {'NEG'}, 'Raised eyebrows for question': {'QUESTION'}}


def expected_cues(cue):
    if cue not in CUES:
        raise ValueError(f'Unknown cue description {cue!r} in the phrase list. Known: {sorted(CUES)}')
    return CUES[cue]


# ---- small metrics -------------------------------------------------------------------------------

def edit_ops(reference, hypothesis):
    """Substitutions, deletions and insertions of the minimum edit script."""
    n, m = len(reference), len(hypothesis)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1,
                          d[i - 1][j - 1] + (reference[i - 1] != hypothesis[j - 1]))
    i, j, s, dele, ins = n, m, 0, 0, 0
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (reference[i - 1] != hypothesis[j - 1]):
            s += int(reference[i - 1] != hypothesis[j - 1])
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            dele, i = dele + 1, i - 1
        else:
            ins, j = ins + 1, j - 1
    return s, dele, ins


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes in n trials."""
    if not n:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0., centre - spread), min(1., centre + spread)


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(p / 100 * len(ordered)) - 1))]


# ---- data -----------------------------------------------------------------------------------------

def load_clips(items):
    clips, skipped = [], []
    for path, label in items:
        try:
            rows = check(np.load(path, allow_pickle=False))
            normalize(rows)
            clips.append((rows, label))
        except (ValueError, OSError) as error:
            skipped.append(f'{path.name}: {error}')
    return clips, skipped


def isolated(rank, clips, known):
    """Top-1 and Top-3 over isolated clips. rank(rows) returns [(label, score), ...] best first."""
    n = len(clips)
    top1 = top3 = 0
    seen, right, wrong = Counter(), Counter(), Counter()
    for rows, label in clips:
        names = [name for name, _ in rank(rows)]
        seen[label] += 1
        if names and names[0] == label:
            top1 += 1
            right[label] += 1
        elif names:
            wrong[(label, names[0])] += 1
        top3 += label in names[:3]
    return dict(n=n, top1=top1, top3=top3, top1_ci=wilson(top1, n), top3_ci=wilson(top3, n),
                per_class={k: [seen[k], right[k]] for k in sorted(seen)},
                confusions=[[a, b, c] for (a, b), c in wrong.most_common()],
                labels_unknown_to_model=sorted(k for k in seen if k not in known))


# ---- continuous recognition ----------------------------------------------------------------------

def run_stream(classifier, rows, fps, aspect, neutral=None):
    """Feed one recording through the same segmenter and cue detector the live call uses."""
    from recognizer.segmenter import Segmenter
    segmenter, detector = Segmenter(classifier), CueDetector()
    step, clock, cues, phrase = 1000 / fps, 0., set(), None
    if neutral is not None:                      # let the eyebrow detector learn this signer's neutral face
        for row in neutral:
            clock += step
            detector.feed(clock, row, aspect)
        detector.reset_motion()
    for row in np.concatenate([rows, np.repeat(rest_row(rows[-1])[None], int(fps * .9), axis=0)]):
        clock += step
        found, _ = detector.feed(clock, row, aspect)
        cues |= found
        done = segmenter.feed(clock, row)
        phrase = done or phrase
    return phrase, cues


def judge(reference, expected_cues, phrase, cues):
    """Gloss errors and what the patient would actually be shown for this take."""
    hypothesis = [label for label, _, _ in phrase] if phrase else []
    s, d, i = edit_ops(reference, hypothesis)
    draft = None
    if phrase:
        draft = Review().start([word(label, score, options) for label, score, options in phrase], cues)
    intended = Review().start([word(g, 1.) for g in reference], expected_cues)
    expected, choices = intended['text'], sorted(intended['meanings'])
    text = draft['text'] if draft else None
    # An ambiguous prompt (for example VOMIT NIGHT TWO) correctly yields no sentence, only the right choices.
    right = (text is not None and text == expected) or (
        expected is None and bool(choices) and bool(draft) and sorted(draft['meanings']) == choices)
    return dict(reference=reference, hypothesis=hypothesis, s=s, d=d, i=i, exact=hypothesis == reference,
                cues=sorted(cues), expected_cues=sorted(expected_cues),
                action=draft['action'] if draft else 'none', text=text, expected_text=expected,
                text_correct=right, wrong_offered=text is not None and text != expected,
                wrong_unconfirmed=bool(draft) and draft['action'] == 'auto' and text != expected)


def summarise(takes):
    ref = sum(len(t['reference']) for t in takes)
    errors = sum(t['s'] + t['d'] + t['i'] for t in takes)
    n = len(takes)
    actions = Counter(t['action'] for t in takes)
    neg = [t for t in takes if 'NEG' in t['expected_cues']]
    return dict(takes=n, reference_glosses=ref, substitutions=sum(t['s'] for t in takes),
                deletions=sum(t['d'] for t in takes), insertions=sum(t['i'] for t in takes),
                wer=errors / ref if ref else None, exact=sum(t['exact'] for t in takes),
                text_correct=sum(t['text_correct'] for t in takes),
                wrong_offered=sum(t['wrong_offered'] for t in takes),
                wrong_unconfirmed=sum(t['wrong_unconfirmed'] for t in takes),
                actions=dict(actions), neg_expected=len(neg),
                neg_found=sum('NEG' in t['cues'] for t in neg),
                neg_false=sum('NEG' in t['cues'] for t in takes if 'NEG' not in t['expected_cues']),
                per_take=takes)


def continuous(classifier, phrases, folder, fps, aspect, neutral):
    takes, missing = [], []
    for phrase in phrases:
        files = sorted((folder / phrase['id']).glob('*.npy'))
        if not files:
            missing.append(phrase['id'])
        for path in files:
            try:
                rows = check(np.load(path, allow_pickle=False))
            except (ValueError, OSError):
                missing.append(f"{phrase['id']}/{path.name}")
                continue
            found, cues = run_stream(classifier, rows, fps, aspect, neutral)
            take = judge(phrase['glosses'], expected_cues(phrase['cue']), found, cues)
            take.update(id=phrase['id'], file=path.name)
            takes.append(take)
    return (summarise(takes) if takes else None), missing


def stitched(classifier, phrases, clinical, fps, aspect, repeats, seed):
    """Benchmark from the test signer's isolated clips joined with interpolated transitions."""
    pool = {}
    for path in sorted(clinical.glob('*/*.npy')):
        try:
            pool.setdefault(path.parent.name, []).append(check(np.load(path, allow_pickle=False)))
        except (ValueError, OSError):
            continue
    rng = np.random.default_rng(seed)
    takes, missing = [], set()
    for phrase in phrases:
        absent = [g for g in phrase['glosses'] if g not in pool]
        if absent:
            missing.update(absent)
            continue
        for k in range(repeats):
            clips = [pool[g][int(rng.integers(len(pool[g])))] for g in phrase['glosses']]
            found, cues = run_stream(classifier, stitch(clips, rng), fps, aspect)
            take = judge(phrase['glosses'], set(), found, cues)   # no head shake or eyebrows were recorded
            take.update(id=phrase['id'], file=f'stitched-{k}')
            takes.append(take)
    return (summarise(takes) if takes else None), sorted(missing)


# ---- ablation ------------------------------------------------------------------------------------

VARIANTS = [
    ('Raw image coordinates', dict(center=False, local=False, velocity=False), False),
    ('Shoulder-centred and scaled', dict(local=False, velocity=False), False),
    ('+ wrist-relative finger shape', dict(velocity=False), False),
    ('+ frame-to-frame velocity', dict(), False),
    ('+ augmentation (the shipped model)', dict(), True),
]


def ablate(base, include, epochs, seeds, batch_size=32):
    from training.train import fit, load, predict
    sets = load(base, include, ('train', 'val', 'test'))
    test = {'clinical': [c for c in sets['test'] if not c[1].startswith('INCLUDE/')],
            'include': [c for c in sets['test'] if c[1].startswith('INCLUDE/')]}
    rows = []
    for name, options, augmentation in VARIANTS:
        featurize = functools.partial(normalize, **options)
        per_seed = []
        for seed in seeds:
            result = fit(sets['train'], sets['val'], epochs, batch_size, seed, featurize, augmentation,
                         log=lambda *a, **k: None)
            ids = {label: i for i, label in enumerate(result['labels'])}
            entry = {}
            for kind, clips in test.items():
                if not clips:
                    continue
                scores = predict(result['net'], np.stack([featurize(a) for a, _ in clips]), batch_size)
                best = np.argsort(-scores, axis=1)[:, :3]
                truth = [ids.get(label, -1) for _, label in clips]
                entry[kind] = dict(n=len(clips),
                                   top1=sum(t == b[0] for t, b in zip(truth, best)) / len(clips),
                                   top3=sum(t in b for t, b in zip(truth, best)) / len(clips))
            per_seed.append(entry)
        rows.append(dict(name=name, seeds=list(seeds), runs=per_seed))
    return rows


# ---- latency and counts --------------------------------------------------------------------------

def latency(folder):
    samples = {}
    files = sorted(Path(folder).glob('*.csv')) if Path(folder).is_dir() else []
    for path in files:
        with path.open(newline='', encoding='utf-8') as handle:
            for row in csv.DictReader(handle):
                if row.get('source') == 'local':
                    try:
                        samples.setdefault(row['metric'], []).append(float(row['ms']))
                    except (KeyError, TypeError, ValueError):
                        continue
    if not samples:
        return None
    return dict(files=[f.name for f in files], metrics={
        m: dict(n=len(v), p50=percentile(v, 50), p95=percentile(v, 95), max=max(v),
                target=TARGETS.get(m)) for m, v in sorted(samples.items())})


def counts(base, include):
    signers = {}
    for path in sorted((base / 'clinical').glob('*/*/*.npy')):
        signers[path.parents[1].name] = signers.get(path.parents[1].name, 0) + 1
    include_clips = {s: sum(1 for _ in (base / 'include/keypoints' / include / s).rglob('*.npy'))
                     for s in ('train', 'val', 'test')} if include != 'none' else {}
    phrase_takes = {p.name: sum(1 for _ in p.glob('*/*.npy')) for p in sorted((base / 'phrases').glob('*'))
                    if p.is_dir()}
    return dict(clinical_clips_by_signer=signers, include_clips=include_clips, phrase_takes_by_signer=phrase_takes)


def shown(path):
    """Project-relative path, so reports never contain the author's personal folders."""
    try:
        return str(Path(path).resolve().relative_to(ROOT)).replace('\\', '/')
    except ValueError:
        return Path(path).name


def commit():
    try:
        out = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True,
                             timeout=10)
        return out.stdout.strip() or 'unknown'
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


# ---- orchestration -------------------------------------------------------------------------------

def gather(args):
    base = Path(args.data)
    out = dict(generated=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
               commit=commit(), data=counts(base, args.include), model=None, synthetic=False,
               isolated_clinical=None, isolated_include=None, continuous=None, stitched=None,
               ablation=None, latency=latency(args.latency), reasons={}, skipped=[])
    phrases = json.loads(Path(args.phrases).read_text(encoding='utf-8-sig'))
    model = Path(args.model)
    classifier = None
    if not model.is_file():
        out['reasons']['model'] = f'No model at {shown(model)}. Train one with python -m training.train.'
    else:
        from recognizer.segmenter import Classifier
        try:
            classifier = Classifier(model, allow_synthetic=args.allow_synthetic)
        except ValueError as error:
            out['reasons']['model'] = f'Refused: {error}. Use --allow-synthetic only to test this pipeline.'
    if classifier:
        meta = json.loads(classifier.engine.get_modelmeta().custom_metadata_map['mauna'])
        out['synthetic'] = bool(meta['synthetic'])
        known = set(classifier.labels)
        splits = meta.get('provenance', {}).get('splits')
        if splits:
            fitted = set(splits['train']) | set(splits['val'])
            leaked = sorted(fitted & set(SPLITS['test']))
            check_text = ('FAILED: test signer was used in training ' + ', '.join(leaked)) if leaked else \
                         f"Passed: test signer {', '.join(SPLITS['test'])} is not among the training and validation signers ({', '.join(sorted(fitted))})"
        else:
            check_text = 'Unverifiable: this model has no split record. Retrain with python -m training.train.'
        out['model'] = dict(path=shown(model), labels=len(known), validation_top1=meta.get('validation_top1'),
                            validation_clips=meta.get('validation_clips'), signer_check=check_text,
                            provenance=meta.get('provenance', {}), missing_clinical=sorted(CLASSES - known))
        clinical, skipped = load_clips((p, l) for p, l in examples(base, 'test', 'none'))
        out['skipped'] += skipped
        if clinical:
            out['isolated_clinical'] = isolated(classifier.ranked, clinical, known)
        else:
            out['reasons']['isolated_clinical'] = 'No usable clips for the held-out signer S05 in data/clinical/S05.'
        if args.include != 'none':
            tests, skipped = load_clips((p, l) for p, l in examples(base, 'test', args.include)
                                        if l.startswith('INCLUDE/'))
            out['skipped'] += skipped
            if tests:
                out['isolated_include'] = isolated(classifier.ranked, tests, known)
            else:
                out['reasons']['isolated_include'] = (f'No extracted {args.include} test clips under '
                                                      'data/include/keypoints. See ROUND_2.md.')
        else:
            out['reasons']['isolated_include'] = 'Not selected (--include none).'
        neutral = None
        neutral_files = sorted((base / 'phrases' / SPLITS['test'][0] / 'NEUTRAL').glob('*.npy'))
        if neutral_files:
            neutral = check(np.load(neutral_files[0], allow_pickle=False))
        out['continuous'], missing = continuous(classifier, phrases, base / 'phrases' / SPLITS['test'][0],
                                                args.fps, args.aspect, neutral)
        out['reasons']['continuous_missing'] = missing
        out['neutral_clip'] = bool(neutral_files)
        if out['continuous'] is None:
            out['reasons']['continuous'] = ('No continuous recordings in data/phrases/S05. Record the 15 prompts '
                                            'with record_clinical.py --phrases.')
        out['stitched'], absent = stitched(classifier, phrases, base / 'clinical' / SPLITS['test'][0],
                                           args.fps, args.aspect, args.stitch_repeats, args.seed)
        out['reasons']['stitched_missing_signs'] = absent
        if out['stitched'] is None:
            out['reasons']['stitched'] = 'The held-out signer has no isolated clips for the phrase vocabulary.'
    if args.ablate:
        needed = [len(list(examples(base, s, args.include))) for s in ('train', 'val', 'test')]
        if all(needed):
            try:
                out['ablation'] = dict(rows=ablate(base, args.include, args.epochs, args.seeds), epochs=args.epochs)
            except ValueError as error:
                out['reasons']['ablation'] = str(error)
        else:
            out['reasons']['ablation'] = 'Needs clips in the train, validation and test splits.'
    else:
        out['reasons']['ablation'] = 'Not run. Add --ablate (trains five models, slow).'
    return out


def pct(v, ci=None):
    if v is None:
        return 'n/a'
    text = f'{100 * v:.1f}%'
    return text + (f' (95% CI {100 * ci[0]:.1f}-{100 * ci[1]:.1f}%)' if ci else '')


def isolated_table(title, r, reason):
    if not r:
        return [f'**{title}:** not evaluated. {reason}', '']
    return [f'**{title}** ({r["n"]} clips)', '',
            '| Metric | Result |', '| --- | --- |',
            f'| Top-1 | {pct(r["top1"] / r["n"], r["top1_ci"])} |',
            f'| Top-3 | {pct(r["top3"] / r["n"], r["top3_ci"])} |', '',
            ('Labels in the test set that the model has no class for (counted as errors): '
             + ', '.join(r['labels_unknown_to_model'])) if r['labels_unknown_to_model'] else
            'Every test label exists in the model.',
            '',
            'Most frequent confusions (true -> predicted, count): ' +
            ('; '.join(f'{a} -> {b} x{c}' for a, b, c in r['confusions'][:8]) or 'none'), '']


def continuous_block(title, r, reason, note):
    if not r:
        return [f'**{title}:** not evaluated. {reason}', '']
    lines = [f'**{title}** ({r["takes"]} takes, {r["reference_glosses"]} reference glosses)', '', note, '',
             '| Metric | Result |', '| --- | --- |',
             f'| Gloss error rate (WER) | {pct(r["wer"])} |',
             f'| Substitutions / deletions / insertions | {r["substitutions"]} / {r["deletions"]} / {r["insertions"]} |',
             f'| Phrases with every gloss correct | {r["exact"]} of {r["takes"]} |',
             f'| Patient shown the intended sentence (or the intended choices) | {r["text_correct"]} of {r["takes"]} |',
             f'| Wrong sentence offered for confirmation | {r["wrong_offered"]} |',
             f'| **Wrong sentence sent with no confirmation** | **{r["wrong_unconfirmed"]}** |',
             f'| Head shake found when expected | {r["neg_found"]} of {r["neg_expected"]} |',
             f'| Head shake found when not expected | {r["neg_false"]} |',
             f'| Review actions | {", ".join(f"{k}: {v}" for k, v in sorted(r["actions"].items()))} |', '']
    return lines


def render(r):
    L = ['# EVAL_REPORT', '']
    if r['synthetic']:
        L += ['> **SYNTHETIC TEST MODEL. These numbers describe artificial motion patterns and say nothing '
              'about Indian Sign Language.**', '']
    L += [f'Generated {r["generated"]} from commit `{r["commit"]}` by `python -m training.evaluate`. '
          'Every figure below was computed from the files named here. A section that could not be computed '
          'says why instead of showing a number.', '', '## 1. Setup', '']
    d = r['data']
    L += ['| Item | Value |', '| --- | --- |',
          '| Clinical isolated clips per signer | ' + (', '.join(f'{k}: {v}' for k, v in d['clinical_clips_by_signer'].items()) or 'none') + ' |',
          '| INCLUDE clips (train / val / test) | ' + (' / '.join(str(d['include_clips'].get(s, 0)) for s in ('train', 'val', 'test')) if d['include_clips'] else 'not used') + ' |',
          '| Continuous phrase takes per signer | ' + (', '.join(f'{k}: {v}' for k, v in d['phrase_takes_by_signer'].items()) or 'none') + ' |',
          f'| Split | train {", ".join(SPLITS["train"])} / validation {", ".join(SPLITS["val"])} / **test {", ".join(SPLITS["test"])} (never used for fitting or tuning)** |']
    m = r['model']
    if m:
        L += [f'| Model | `{m["path"]}`, {m["labels"]} classes, best validation Top-1 {pct(m["validation_top1"])} on {m["validation_clips"]} clips |',
              f'| Signer independence | {m["signer_check"]} |']
        if m['missing_clinical']:
            L += [f'| Clinical signs the model cannot predict | {", ".join(m["missing_clinical"])} |']
    else:
        L += [f'| Model | not evaluated. {r["reasons"].get("model", "")} |']
    L += ['']
    if r['skipped']:
        L += [f'{len(r["skipped"])} clips were unusable and left out: ' + '; '.join(r['skipped'][:10]) +
              (' ...' if len(r['skipped']) > 10 else ''), '']
    if m:
        L += ['The validation accuracy above was used to pick the checkpoint. It is **not** a test result.', '']
    L += ['## 2. Isolated sign accuracy', '']
    L += isolated_table('Held-out signer S05, clinical vocabulary', r['isolated_clinical'],
                        r['reasons'].get('isolated_clinical', r['reasons'].get('model', '')))
    L += isolated_table('Official INCLUDE-50 test split', r['isolated_include'],
                        r['reasons'].get('isolated_include', r['reasons'].get('model', '')))
    L += ['## 3. Continuous recognition', '',
          'Each take goes through the same segmenter, cue detector and review rules as the live call, '
          'followed by 0.9 s of resting hands. Gloss error rate is the edit distance to the reference '
          'glosses divided by the number of reference glosses.', '']
    L += continuous_block('Genuine continuous phrases (S05)', r['continuous'],
                          r['reasons'].get('continuous', r['reasons'].get('model', '')),
                          'This is the number the brief asks for.' +
                          ('' if r.get('neutral_clip') else ' The eyebrow (question) cue was **not** evaluated: it needs a '
                           'neutral-face clip at data/phrases/S05/NEUTRAL.'))
    if r['reasons'].get('continuous_missing'):
        L += ['Prompts with no recording: ' + ', '.join(r['reasons']['continuous_missing']), '']
    L += continuous_block('Stitched phrases (S05 isolated clips + interpolated transitions)', r['stitched'],
                          r['reasons'].get('stitched', r['reasons'].get('model', '')),
                          'A fallback that measures segmentation of chained signs. Transitions are interpolated, '
                          'not signed, so this is optimistic. It does not replace the genuine recordings.')
    L += ['## 4. Normalisation ablation', '']
    a = r['ablation']
    if a:
        L += [f'Each variant was trained from scratch for {a["epochs"]} epochs on identical splits.', '',
              '| Variant | Clinical S05 Top-1 | Clinical S05 Top-3 | INCLUDE Top-1 |', '| --- | --- | --- | --- |']
        for row in a['rows']:
            def cell(kind, key):
                v = [run[kind][key] for run in row['runs'] if kind in run]
                if not v:
                    return 'n/a'
                return f'{100 * sum(v) / len(v):.1f}%' + (f' ({100 * min(v):.0f}-{100 * max(v):.0f}% over {len(v)} seeds)' if len(v) > 1 else '')
            L += [f'| {row["name"]} | {cell("clinical", "top1")} | {cell("clinical", "top3")} | {cell("include", "top1")} |']
        L += ['', 'Differences smaller than the seed-to-seed range are noise.', '']
    else:
        L += [f'Not evaluated. {r["reasons"].get("ablation", "")}', '']
    L += ['## 5. Latency', '']
    t = r['latency']
    if t:
        L += [f'From {", ".join(t["files"])}. Only samples each laptop measured itself are counted.', '',
              '| Metric | Samples | Median | 95th percentile | Max | Target | Result |', '| --- | --- | --- | --- | --- | --- | --- |']
        for name, v in t['metrics'].items():
            target = v['target']
            verdict = 'collecting' if v['n'] < 5 and target else '-' if not target else ('within' if v['p95'] <= target else 'over')
            L += [f'| {name} | {v["n"]} | {v["p50"]:.0f} ms | {v["p95"]:.0f} ms | {v["max"]:.0f} ms | '
                  f'{f"< {target} ms" if target else "-"} | {verdict} |']
        L += ['', 'Sign to doctor excludes the patient\'s review time (`p2d_review`), which is listed separately. '
              'See ROUND_5.md for what each number starts and stops at.', '']
    else:
        L += ['Not evaluated. No CSV files in eval/latency. On each laptop press Download CSV on the latency '
              'table after a rehearsal and save both files there.', '']
    L += ['## 6. Safety', '']
    for key in ('continuous', 'stitched'):
        s = r[key]
        if s:
            L += [f'- {key}: {s["wrong_unconfirmed"]} wrong sentences reached the doctor without confirmation, '
                  f'{s["wrong_offered"]} wrong sentences were offered to the patient for confirmation '
                  f'(out of {s["takes"]} takes). Offered sentences still depend on the patient noticing the error.']
    if not (r['continuous'] or r['stitched']):
        L += ['Not evaluated. No continuous takes were scored.']
    L += ['', 'Rules covered by unit tests rather than by this report: minimum-confidence gating, Top-3 correction, '
          'stale-approval rejection, and rejection of language-model text that adds a symptom, a number or a '
          'medicine (tests/test_review.py).', '',
          '## 7. Limitations', '',
          '- Scores come from a model trained on a small, student-recorded vocabulary. They do not establish '
          'clinical reliability.',
          '- ISL gloss orders and the sentence templates have not been reviewed by fluent signers.',
          '- One held-out signer gives a wide interval. Report the intervals, not just the percentages.',
          '- Plan B (a CTC model trained on stitched phrases) was not built. Continuous recognition uses '
          'motion segmentation followed by isolated classification.',
          '- No confusion-matrix image is produced. The confusion lists are in eval/*.csv.', '',
          '## 8. Reproduce', '',
          '```powershell', 'python -m training.train --include include50 --epochs 20',
          'python -m training.evaluate --all --seeds 0 1 2', '```', '']
    return '\n'.join(L)


def export(r, folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'results.json').write_text(json.dumps(r, indent=1, default=list), encoding='utf-8')
    for key, name in (('isolated_clinical', 'confusion_clinical.csv'), ('isolated_include', 'confusion_include.csv')):
        if r[key]:
            with (folder / name).open('w', newline='', encoding='utf-8') as handle:
                writer = csv.writer(handle)
                writer.writerow(['true', 'predicted', 'count'])
                writer.writerows(r[key]['confusions'])
    takes = [t for key in ('continuous', 'stitched') if r[key] for t in r[key]['per_take']]
    if takes:
        with (folder / 'phrases.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(['id', 'file', 'reference', 'hypothesis', 'S', 'D', 'I', 'action', 'text', 'expected_text'])
            for t in takes:
                writer.writerow([t['id'], t['file'], ' '.join(t['reference']), ' '.join(t['hypothesis']),
                                 t['s'], t['d'], t['i'], t['action'], t['text'], t['expected_text']])


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--all', action='store_true', help='Evaluate everything, including the slow ablation')
    cli.add_argument('--ablate', action='store_true')
    cli.add_argument('--model', default=str(ROOT / 'models/signs.onnx'))
    cli.add_argument('--data', default=str(DATA))
    cli.add_argument('--include', choices=['include50', 'include', 'none'], default='include50')
    cli.add_argument('--phrases', default=str(DATA / 'phrases15.json'))
    cli.add_argument('--latency', default=str(ROOT / 'eval/latency'))
    cli.add_argument('--out', default=str(ROOT / 'EVAL_REPORT.md'))
    cli.add_argument('--artifacts', default=str(ROOT / 'eval'))
    cli.add_argument('--fps', type=float, default=30., help='Frame rate of the recordings')
    cli.add_argument('--aspect', type=float, default=4 / 3, help='Recording width / height')
    cli.add_argument('--epochs', type=int, default=20)
    cli.add_argument('--seeds', type=int, nargs='+', default=[0])
    cli.add_argument('--stitch-repeats', type=int, default=5)
    cli.add_argument('--seed', type=int, default=0)
    cli.add_argument('--allow-synthetic', action='store_true', help='Pipeline tests only')
    args = cli.parse_args(argv)
    args.ablate = args.ablate or args.all
    results = gather(args)
    Path(args.out).write_text(render(results), encoding='utf-8')
    export(results, Path(args.artifacts))
    print('Wrote', args.out)
    return results


if __name__ == '__main__':
    main()
