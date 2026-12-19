"""Isolate Python capture packages from other projects on this laptop."""
import os
import subprocess
import sys
import venv
from pathlib import Path
from setup_tracking import ROOT, setup

if __name__=='__main__':
    if sys.version_info[:2] not in [(3,10),(3,11),(3,12)]:
        raise SystemExit('Run with Python 3.10 through 3.12.')
    env=ROOT/'.venv-record'
    python=env/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.exists():
        venv.create(env,with_pip=True)
    subprocess.run([str(python),'-m','pip','install','-r',str(ROOT/'requirements-record.txt')],check=True)
    setup()
    subprocess.run([str(python),'-c','from landmarks import Detector; d=Detector(); d.close()'],
                   cwd=ROOT/'training',check=True)
    print('Camera recorder and model ready.')
