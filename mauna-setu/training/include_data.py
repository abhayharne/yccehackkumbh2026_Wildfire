"""Fetch AI4Bharat manifests and extract just listed clips from Zenodo zip files."""
import argparse
import hashlib
import json
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parents[1]/'data/include'
RAW = 'https://raw.githubusercontent.com/AI4Bharat/INCLUDE/master/train_test_paths/'
ZENODO = 'https://zenodo.org/api/records/4010759'


def safe_path(line):
    path = PurePosixPath(line.strip().replace(chr(92),'/'))
    if (path.is_absolute() or len(path.parts)<3 or '..' in path.parts or ':' in str(path)
            or path.suffix.lower() not in ('.mov','.mp4','.avi','.mkv','.m4v')):
        raise ValueError('Unexpected official video path '+str(path))
    return path


def manifests(dataset,fetch=False,base=BASE):
    entries = {}
    for split in ('train','val','test'):
        name = f'{dataset}_{split}.txt'
        path = base/'splits'/name
        if fetch and not path.exists():
            with urllib.request.urlopen(RAW+name,timeout=30) as source:
                data = source.read().decode('utf-8-sig')
            lines = [safe_path(line) for line in data.splitlines() if line.strip()]
            if not lines:
                raise ValueError('Empty manifest')
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(data,encoding='utf-8')
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():
                continue
            clip = safe_path(line)
            if clip in entries and entries[clip]!=split:
                raise ValueError('Clip overlaps official splits: '+str(clip))
            entries[clip] = split
    return entries


def unpack(archive,needed,root):
    # Never use an archive-supplied path to write outside the official manifest.
    lookup = {str(p).casefold():p for p in needed}
    short = {str(PurePosixPath(*p.parts[-2:])).casefold():p for p in needed}
    depths = sorted({len(p.parts) for p in needed}, reverse=True)
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            parts = PurePosixPath(item.filename.replace(chr(92),'/')).parts
            path = next((lookup[key] for depth in depths
                         if (key := '/'.join(parts[-depth:]).casefold()) in lookup), None)
            if not path and len(parts)>=2:
                path = short.get('/'.join(parts[-2:]).casefold())
            if path not in needed:
                continue
            dest = root/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp = dest.with_suffix(dest.suffix+'.part')
            with z.open(item) as src,tmp.open('wb') as out:
                shutil.copyfileobj(src,out)
            tmp.replace(dest)
            needed.remove(path)


def download(item,archive):
    algorithm,expected = item['checksum'].split(':')
    digest = hashlib.new(algorithm)
    with urllib.request.urlopen(item['links']['self'],timeout=120) as response, archive.open('wb') as out:
        for block in iter(lambda:response.read(1024*1024),b''):
            digest.update(block)
            out.write(block)
    if digest.hexdigest()!=expected:
        raise ValueError('Archive checksum mismatch')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset',choices=('include50','include'),default='include50')
    parser.add_argument('--download',action='store_true',help='Fetch large video archives')
    parser.add_argument('--archives',type=Path,help='Use local ZIPs with previously downloaded split files')
    args = parser.parse_args()
    entries = manifests(args.dataset,fetch=not args.archives)
    root = BASE/'raw'
    needed = {p for p in entries if not (root/p).exists()}
    print(len(entries),'official entries.',len(needed),'missing.')
    if not needed:
        return
    if args.archives:
        for path in args.archives.glob('*.zip'):
            unpack(path,needed,root)
    else:
        with urllib.request.urlopen(ZENODO,timeout=30) as response:
            files = [item for item in json.load(response)['files'] if item['key'].lower().endswith('.zip')]
        if not files:
            raise ValueError('No ZIP archives listed')
        print('Maximum network transfer %.2f GB. Only selected videos are kept.'%(sum(f['size'] for f in files)/1e9))
        if not args.download:
            return print('Use --download to start.')
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            archive = Path(tmp)/'part.zip'
            for item in files:
                if not needed:
                    break
                if shutil.disk_usage(tmp).free < item['size']*2:
                    raise SystemExit('Insufficient space for next archive')
                print('Fetching',item['key'],flush=True)
                download(item,archive)
                unpack(archive,needed,root)
                archive.unlink()
                print(len(needed),'clips still missing')
    if needed:
        raise SystemExit(f'{len(needed)} missing clips, e.g. {next(iter(needed))}. Check the archive layout.')


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,zipfile.BadZipFile) as err:
        raise SystemExit(f'INCLUDE import incomplete: {err}')
