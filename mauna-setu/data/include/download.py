"""Download only the official INCLUDE ZIP archives. Run again to resume."""
from pathlib import Path
import argparse
import hashlib
import shutil
import subprocess
import sys
import zipfile

SOURCE = 'https://zenodo.org/records/4010759/files/'
DEST = Path.home() / 'Downloads' / 'MAUNA-INCLUDE'
# Zenodo 4010759. File name, upper estimate in decimal MB, and record MD5.
FILES = """Days_and_Time_3of3.zip 854 c452f0e3a4a8584a1cd35782d9dc0776
Days_and_Time_1of3.zip 1251 a8b4b6b9cb0dd49baa8bd1e7c7c9f14d
Days_and_Time_2of3.zip 1051 59f623e6b96513f2ff0d03f64611e5e0
Greetings_1of2.zip 1651 457624ce89b2d32520d6b61bd1f113a2
Greetings_2of2.zip 1251 2dd843662545b0ca57e79cff84562698
Society_1of3.zip 1451 3908f0b3fa504fe4856abb63302ddb8e
Society_2of3.zip 1451 5b39c99ad8a20fa1369363952f776803
Society_3of3.zip 1151 d982c072f03e581e3c90692c17a418ac
Jobs_1of2.zip 1551 35a382630079c9d2379a39203dcff187
Jobs_2of2.zip 1751 8793ec5786836ce89010d7367317e490
Places_1of4.zip 1451 abfc39ae673772bd944b0fd043317058
Places_2of4.zip 1451 861c2ee728a919162d8bff1e461b8699
Places_3of4.zip 1551 69e0b24479b6c78632e75f3fa55ec380
Places_4of4.zip 1151 579a62cb9789c753d6dfa5ae6f478ae3
Pronouns_1of2.zip 1451 854b5510d0fd07b8c85cb4dda37492b6
Pronouns_2of2.zip 947 5fdb1cc5266be67136aca15509c978ba
Adjectives_1of8.zip 1351 aaa8281b31454aab89ea73ac2536d87f
Adjectives_2of8.zip 1451 3ab2ac5807fe618db236b1986f61518e
Adjectives_3of8.zip 1451 a39b68944aa8d0b64d794eb67c95d523
Adjectives_4of8.zip 1251 62e20ec505ff28424c57cc69b26828e4
Adjectives_5of8.zip 1351 9388d6b0a0db9b0b8b0c44d1234a437a
Adjectives_6of8.zip 1251 5a8395d4b445dd3c98f1aab576f1be2c
Adjectives_7of8.zip 1351 161eef14bda5b075dd821fd2dcdb300d
Adjectives_8of8.zip 836 5b0cfd4a2e686d76f691d51fc647091f
Animals_1of2.zip 1851 280040ce500e93df1f1794ed312f0b71
Animals_2of2.zip 1151 4e97d1f3ba6907dc38faab1ea9c7f7ac
Clothes_1of2.zip 1451 4f7149ec93b0c2c86adea96950d23fbf
Clothes_2of2.zip 1451 5b3a2538560c21ad5e5ae0c978f4814e
Colours_1of2.zip 1351 097cf76e442f92a66ff71cad5738b409
Colours_2of2.zip 1551 1ac3c8d153c0b77156dfcca9cc72747e
Electronics_1of2.zip 927 88307ac32a6656d7f20fb236deef7cb2
Electronics_2of2.zip 825 2eb262e5e543ed34c654304b78b45b49
Home_1of4.zip 1251 af23a9589ad569a75c54782622601393
Home_2of4.zip 1351 05bc37979fa5226506cefbef90bede69
Home_3of4.zip 1151 c3c5a6fd6524dca5fcfd26abcb98cdcb
Home_4of4.zip 874 6cbd32c268c94fc7143c0b710c889187
Means_of_Transportation_1of2.zip 1851 6f4ecf8589e8953b7c5b80e839ed4f44
Means_of_Transportation_2of2.zip 1651 ae50c82dbe19ef80ff5d4a9394ddf4db
People_1of5.zip 1351 5edbd0af6c5464c4235a09da0ebe47e9
People_2of5.zip 1351 037c7b5cebf482b98e166a9c2848c9ee
People_3of5.zip 1651 bf984fa782825974b3f4667a480ecdd1
People_4of5.zip 1351 b658bcae21a70d323e65864205551bb0
People_5of5.zip 1351 d491f601b95f926bb5c9d3842f694a98
Seasons_1of1.zip 1351 56e2f91d852574c8995320d6e4d8205c"""

def valid(path, expected):
    if not path.is_file() or not zipfile.is_zipfile(path):
        return False
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'md5').hexdigest() == expected

def fetch(folder, entry):
    name, mb, checksum = entry
    dest = folder / name
    part = folder / (name + '.part')
    if dest.exists():
        if not valid(dest, checksum):
            sys.exit(f'Existing file differs from Zenodo. Preserved {dest}')
        return
    if not valid(part, checksum):
        if shutil.disk_usage(folder).free < 6_000_000_000 + int(mb)*1_000_000:
            sys.exit('Paused to preserve 6 GB of disk space. Free space and run again.')
        proc = subprocess.run(['curl.exe','--disable','--fail','--location','--proto','=https',
            '--connect-timeout','30','--speed-time','90','--speed-limit','1024',
            '--retry','4','--retry-delay','5','--progress-bar','--continue-at','-',
            '--output', str(part), SOURCE + name + '?download=1'])
        if proc.returncode:
            sys.exit(f'Transfer failed ({proc.returncode}). Rerun to resume from {folder}.')
        if not valid(part, checksum):
            sys.exit(f'Checksum mismatch. Inspect or move {part} before retrying.')
    part.rename(dest)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder',type=Path,default=DEST)
    parser.add_argument('--check',action='store_true',help='Check local clip lists and queue offline')
    args = parser.parse_args()
    entries = [line.split() for line in FILES.splitlines()]
    if args.check:
        assert len(set(n for n,_,_ in entries)) == len(entries) == 44
        assert all(len(bytes.fromhex(h)) == 16 for _,_,h in entries)
        splits = Path(__file__).parent / 'splits'
        paths = set()
        for s in ['train','val','test']:
            lines = (splits / f'include_{s}.txt').read_text(encoding='utf-8-sig').splitlines()
            assert not paths.intersection(lines)
            paths.update(lines)
            print(s, len(lines))
        assert len(paths) == 4292
        assert {x.split('/')[0] for x in paths} == {n.rsplit('_',1)[0] for n,_,_ in entries}
        print('Verified 4292 paths across 15 categories. 44 ZIPs in queue.')
        return
    args.folder.mkdir(parents=True,exist_ok=True)
    print('Destination:',args.folder,flush=True)
    for i,entry in enumerate(entries,1):
        print(f'[{i}/{len(entries)}] {entry[0]}',flush=True)
        fetch(args.folder,entry)
        print('Verified',entry[0],flush=True)
    print('All INCLUDE archives verified. No extraction performed.')

if __name__ == '__main__':
    main()

