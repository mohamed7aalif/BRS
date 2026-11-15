"""Create a private, restorable BRS ZIP without credentials or training datasets.

Includes current application assets, a consistent catalogue database snapshot,
the exact selected classifier and pretrained backbone, and restoration notes.
The source project is never modified. Python environments are not portable and
are represented by a dependency list instead of copying an entire environment.
"""
import csv
import hashlib
import importlib.metadata
import io
import json
import sqlite3
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'brs'
PREFIX='BRS_Full_System/'
SKIP_DIRS={'.git','.runtime','__pycache__','.venv','node_modules','.wrangler','.cache','.pytest_cache'}

def main():
    date=datetime.now(timezone(timedelta(hours=5))).strftime('%Y-%m-%d')
    output=ROOT/f'BRS_Full_System_{date}.zip'
    counter=2
    while output.exists():
        output=ROOT/f'BRS_Full_System_{date}_{counter}.zip';counter+=1
    temporary=output.with_suffix('.partial.zip')
    work=ROOT/'output/system_package'
    work.mkdir(parents=True,exist_ok=True)
    files={}
    def add(path):
        path=Path(path)
        if not path.resolve().is_relative_to(ROOT.resolve()):raise ValueError('Outside project: '+str(path))
        if not path.is_file():raise FileNotFoundError(path)
        files[path.relative_to(ROOT).as_posix()]=path
    for path in APP.rglob('*'):
        relative=path.relative_to(APP)
        if any(part in SKIP_DIRS or part.startswith(('web_check_','guide_check_','evaluation_')) for part in relative.parts):continue
        if path.is_file() and path.suffix.lower() not in {'.pyc','.log'} and not path.name.startswith('.env') and path.name!='owner.json':
            add(path)
    for relative in ['birds525/common.py','birds525/data/classes.json']:
        add(ROOT/relative)
    run=ROOT/'birds524_maldives/experiments/dinov3/runs/experiment_01'
    for relative in ['SELECTED.json','config.json','classes.json','candidates/augmented_mlp/best.pt','candidates/augmented_mlp/recipe.json']:
        add(run/relative)
    pretrained=ROOT/'combined_birds/experiments/dinov3/runs/experiment_01'
    add(pretrained/'PRETRAINED.json')
    meta=json.loads((pretrained/'PRETRAINED.json').read_text(encoding='utf-8'))
    for name in meta['files_sha256']:add(pretrained/'backbone'/name)
    # Capture public species data consistently while the live app stays running.
    snapshot=work/'species_combined634.sqlite3'
    with sqlite3.connect(APP/'.runtime/species_combined634.sqlite3') as source,sqlite3.connect(snapshot) as target:
        source.backup(target)
    generated={'brs/.runtime/species_combined634.sqlite3':snapshot.read_bytes()}
    sys.path.insert(0,str(APP/'.vendor'))
    packages=['torch','torchvision','transformers','huggingface-hub','safetensors','numpy','Pillow','Flask','waitress']
    versions={name:importlib.metadata.version(name) for name in packages}
    generated['ENVIRONMENT.json']=json.dumps(dict(python=sys.version,packages=versions,
        note='Recorded working environment; recreate PyTorch for your hardware. No Python environment is copied.'),indent=2).encode()
    requirements=['# Install matching PyTorch/torchvision for your hardware first.','# Recorded working CUDA wheels: torch '+versions['torch']+', torchvision '+versions['torchvision']]
    requirements += [name+'=='+versions[name] for name in packages if name not in {'torch','torchvision'}]
    generated['requirements-system.txt']=('\n'.join(requirements)+'\n').encode()
    generated['START_BRS.ps1']=r'''param([string]$PythonExecutable="",[string]$TunnelHost="",[switch]$Cpu)
Set-Location -LiteralPath $PSScriptRoot
if (-not $PythonExecutable) {
    foreach ($candidate in @('.venv\Scripts\python.exe','combined_birds\experiments\dinov3\.venv\Scripts\python.exe')) {
        if (Test-Path -LiteralPath $candidate) { $PythonExecutable=(Resolve-Path -LiteralPath $candidate).Path; break }
    }
}
if (-not $PythonExecutable) { throw 'Provide -PythonExecutable with the path to your working BRS Python environment. See RESTORE_BRS.md.' }
$brsArguments=@('brs/app.py')
if ($TunnelHost) { $brsArguments+=@('--tunnel-host',$TunnelHost) }
if ($Cpu) { $brsArguments+='--cpu' }
& $PythonExecutable @brsArguments
'''.encode()
    generated['RESTORE_BRS.md']=(APP/'FULL_SYSTEM_BACKUP.md').read_bytes()
    manifest=[]
    total=sum(p.stat().st_size for p in files.values())
    print(f'Packaging {len(files)} source files, {total/1e9:.2f} GB before compression.',flush=True)
    with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as archive:
        for index,(relative,path) in enumerate(sorted(files.items()),1):
            info=zipfile.ZipInfo.from_file(path,PREFIX+relative,strict_timestamps=False)
            info._compresslevel=1
            info.compress_type=zipfile.ZIP_STORED if path.suffix.lower() in {'.jpg','.jpeg','.png','.webp','.ttf','.woff','.woff2'} else zipfile.ZIP_DEFLATED
            digest=hashlib.sha256();size=0
            with path.open('rb') as source,archive.open(info,'w',force_zip64=True) as destination:
                while chunk:=source.read(4*1024*1024):
                    digest.update(chunk);destination.write(chunk);size+=len(chunk)
            manifest.append(dict(path=relative,bytes=size,sha256=digest.hexdigest()))
            if index%300==0:print(f'{index}/{len(files)} files archived',flush=True)
        for relative,data in generated.items():
            archive.writestr(PREFIX+relative,data)
            manifest.append(dict(path=relative,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
        archive.writestr(PREFIX+'PACKAGE_MANIFEST.json',json.dumps(manifest,indent=2))
    print('Verifying every archive entry...',flush=True)
    with zipfile.ZipFile(temporary) as archive:
        bad=archive.testzip()
        if bad:raise RuntimeError('ZIP integrity failure: '+bad)
        names=archive.namelist()
        if any('/owner.json' in name or '/.git/' in name or name.endswith('/.env') for name in names):raise RuntimeError('Unexpected private file in ZIP')
    temporary.replace(output)
    report=dict(archive=str(output),bytes=output.stat().st_size,files=len(manifest),integrity='All ZIP entries passed CRC verification',
        included=['Application and reference photos','Current species database snapshot','Selected classifier and exact DINOv3 backbone','Bird detector','Dependencies and restore instructions'],
        excluded=['Owner password and session secret','Tokens and Git credentials','Temporary uploads and caches','Training datasets and previous experiments','Python virtual environments'])
    (work/'PACKAGE_REPORT.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)

if __name__=='__main__':main()
