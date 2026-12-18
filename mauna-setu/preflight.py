"""Stage preflight: check one laptop before the demo.

    python preflight.py --role patient
    python preflight.py --role doctor

Prints PASS, WARN or FAIL for each item with the fix. Exit code 1 means at least one FAIL.
It never opens the camera or microphone, so check those by eye (STAGE_RUNBOOK.md).
"""
import argparse
import json
import os
import shutil
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PASS, WARN, FAIL = 'PASS', 'WARN', 'FAIL'
CHROME_PATHS = [r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
                '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']


def item(status, title, detail='', fix=''):
    return dict(status=status, title=title, detail=detail, fix=fix)


def check_python():
    ok = sys.version_info >= (3, 10)
    return item(PASS if ok else FAIL, 'Python 3.10 or newer', sys.version.split()[0],
                '' if ok else 'Install Python 3.12.')


def check_packages(names):
    out = []
    for name in names:
        try:
            __import__(name)
            out.append(item(PASS, f'Package {name}'))
        except ImportError:
            out.append(item(FAIL, f'Package {name}', 'not installed',
                            'python -m pip install -r requirements-recognition.txt'))
    return out


def check_vendor(root=ROOT):
    from signaling.server import PAGES
    missing = [name for url, name in PAGES.items() if url.startswith('/vendor/') and not (root / 'web' / name).is_file()]
    if missing:
        return item(FAIL, 'MediaPipe browser files', f'{len(missing)} missing, e.g. {missing[0]}',
                    'python setup_tracking.py (needs internet once)')
    return item(PASS, 'MediaPipe browser files')


def check_model(root=ROOT):
    path = root / 'models/signs.onnx'
    if not path.is_file():
        alternate = root / 'models/openhands/include_stgcn.onnx'
        if alternate.is_file():
            try:
                from recognizer.openhands import OpenHands
                model = OpenHands(alternate)
            except Exception as error:
                return [item(FAIL, 'OpenHands ST-GCN', str(error), 'python setup_openhands.py')]
            return [item(PASS, 'OpenHands ST-GCN', f'{len(model.labels)} isolated signs'),
                    item(WARN, 'Clinical model', 'Single signs only. Clinical phrases are unavailable.',
                         'Collect clinical samples and train the clinical model for sentence mode.')]
        return [item(FAIL, 'Trained sign model', f'{path} not found', 'python setup_openhands.py or train the clinical classifier')]
    try:
        from recognizer.segmenter import Classifier
        classifier = Classifier(path)
    except ValueError as error:
        return [item(FAIL, 'Trained sign model', str(error),
                     'Train on real recordings: python -m training.train. Synthetic test models cannot be used live.')]
    except Exception as error:                      # unreadable or corrupt file
        return [item(FAIL, 'Trained sign model', f'cannot load: {error}', 'Retrain or restore the backup copy.')]
    out = [item(PASS, 'Trained sign model', f'{len(classifier.labels)} classes')]
    phrases = json.loads((root / 'data/phrases15.json').read_text(encoding='utf-8-sig'))
    needed = {g for p in phrases for g in p['glosses']}
    lacking = sorted(needed - set(classifier.labels))
    out.append(item(WARN if lacking else PASS, 'Model covers the 15 test phrases',
                    ('cannot recognise: ' + ', '.join(lacking)) if lacking else '',
                    'Record these signs with all signers and retrain.' if lacking else ''))
    return out


def check_clips(root=ROOT):
    path = root / 'web/src/avatar/clips.json'
    if not path.is_file():
        return item(WARN, 'Avatar sign clips', 'none built, the avatar shows text only',
                    'python -m training.build_avatar_clips (after recording)')
    try:
        count = len(json.loads(path.read_text(encoding='utf-8'))['clips'])
    except (ValueError, KeyError, OSError):
        return item(FAIL, 'Avatar sign clips', 'clips.json is unreadable', 'python -m training.build_avatar_clips')
    return item(PASS if count >= 40 else WARN, 'Avatar sign clips', f'{count} of 45 signs')


def check_recordings(root=ROOT):
    counts = {p.name: sum(1 for _ in p.glob('*/*.npy')) for p in sorted((root / 'data/clinical').glob('S*'))}
    phrases = sum(1 for _ in (root / 'data/phrases').glob('*/*/*.npy'))
    detail = ', '.join(f'{k}: {v}' for k, v in counts.items()) or 'no recordings'
    ok = len(counts) >= 5 and min(counts.values()) > 0 and phrases > 0
    return item(PASS if ok else WARN, 'Recordings for signer-independent evaluation',
                f'{detail}; continuous phrase takes: {phrases}',
                '' if ok else 'Record S01-S05 and the 15 continuous prompts (ROUND_2.md).')


def check_ports(ports=(5173, 8000)):
    out = []
    for port in ports:
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
                out.append(item(PASS, f'Port {port} is free'))
            except OSError:
                out.append(item(FAIL, f'Port {port} is in use', 'an old MAUNA server may still be running',
                                'Close the old terminal (Ctrl+C) or end its python.exe in Task Manager.'))
    return out


def find_chrome():
    return next((p for p in CHROME_PATHS if os.path.isfile(p)), None) or shutil.which('chrome') \
        or shutil.which('google-chrome')


def check_chrome():
    path = find_chrome()
    return item(PASS if path else FAIL, 'Google Chrome installed', path or 'not found',
                '' if path else 'Install Chrome. Live speech captions and the call are tested on Chrome only.')


def lan_addresses():
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:       # no packet is sent
            probe.connect(('10.255.255.255', 1))
            found.add(probe.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith('127.') and not a.startswith('169.254.'))


def check_network(role, offline=False):
    out = []
    addresses = lan_addresses()
    detail = ', '.join(addresses) or 'no network address found'
    out.append(item(PASS if addresses else FAIL, 'Local network address', detail,
                    '' if addresses else 'Join the same Wi-Fi or hotspot as the other laptop.'))
    if role == 'patient' and addresses:
        out.append(item(PASS, 'Command for the doctor laptop', f'python run.py --connect {addresses[0]}:5173'))
    if role == 'doctor' and not offline:
        try:
            socket.create_connection(('www.google.com', 443), 3).close()
            out.append(item(PASS, 'Internet (live speech captions)'))
        except OSError:
            out.append(item(WARN, 'Internet (live speech captions)', 'unreachable',
                            "Chrome's speech recognition needs internet. The typed box still works."))
    return out


def check_report(root=ROOT):
    path = root / 'EVAL_REPORT.md'
    if not path.is_file():
        return item(WARN, 'EVAL_REPORT.md', 'missing', 'python -m training.evaluate --all')
    text = path.read_text(encoding='utf-8')
    gaps = text.count('not evaluated') + text.count('Not evaluated')
    if 'SYNTHETIC TEST MODEL' in text:
        return item(FAIL, 'EVAL_REPORT.md', 'was generated from a synthetic test model', 'Regenerate it with the real model.')
    return item(WARN if gaps else PASS, 'EVAL_REPORT.md', f'{gaps} sections not evaluated' if gaps else 'complete',
                'python -m training.evaluate --all' if gaps else '')


def run(role, root=ROOT, offline=False):
    results = [check_python()]
    if role in ('patient', 'both'):
        results += check_packages(['websockets', 'numpy', 'onnxruntime'])
        results += [check_vendor(root)] + check_model(root) + [check_clips(root)] + check_ports((5173, 8000))
    else:
        results += check_packages(['websockets']) + check_ports((5173,))
    results += [check_chrome()] + check_network(role, offline) + [check_report(root)]
    if role in ('patient', 'both'):
        results.append(check_recordings(root))
    return results


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    cli.add_argument('--role', choices=['patient', 'doctor', 'both'], required=True)
    cli.add_argument('--offline', action='store_true', help='Skip the internet check')
    args = cli.parse_args(argv)
    results = run(args.role, ROOT, args.offline)
    for r in results:
        line = f"[{r['status']}] {r['title']}" + (f" - {r['detail']}" if r['detail'] else '')
        print(line)
        if r['fix'] and r['status'] != PASS:
            print(f"       fix: {r['fix']}")
    failed = sum(r['status'] == FAIL for r in results)
    warned = sum(r['status'] == WARN for r in results)
    print(f'\n{len(results) - failed - warned} passed, {warned} warnings, {failed} failed.')
    print('Still check by eye: camera framing, ring light, microphone level, speakers, both laptops on the same network.')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
