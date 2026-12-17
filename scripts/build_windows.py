"""Build an executable distribution with Python dependencies and optional portable XeLaTeX."""
import argparse
import hashlib
import json
import importlib.metadata
import shutil
import subprocess
import sys
import zipfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def build(with_tex=True,package_only=False):
    if sys.platform!='win32':
        raise SystemExit('Build this distribution on Windows.')
    # Never let PyInstaller --noconfirm remove a directory holding a user's data.
    output=ROOT/'build'/'release-staging'
    if (output/'PaperWeave'/'data').exists():
        output=ROOT/'build'/('release-staging-'+str(time.time_ns()))
    command=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',
        '--name','PaperWeave','--distpath',str(output),'--workpath',str(ROOT/'build'/'pyinstaller'),
        '--specpath',str(ROOT/'build'),'--add-data',str(ROOT/'static')+';static',
        '--collect-data','babel','--collect-data','uvicorn','--collect-submodules','uvicorn',
        '--hidden-import','app.main','--hidden-import','pymupdf','--hidden-import','_winapi']
    for excluded in ['torch','tensorflow','matplotlib','PyQt5','PySide6','scipy','pandas','IPython','notebook']:
        command.extend(['--exclude-module',excluded])
    command.append(str(ROOT/'desktop.py'))
    if not package_only:
        subprocess.run(command,cwd=ROOT,check=True)
    app=output/'PaperWeave'
    for name in ['README.md','LICENSE','THIRD_PARTY_NOTICES.md']:
        if (ROOT/name).exists():
            shutil.copy2(ROOT/name,app/name)
    licenses=app/'THIRD_PARTY_LICENSES'
    versions=[]
    for distribution in importlib.metadata.distributions():
        package=distribution.metadata.get('Name','unknown')
        versions.append(package+'=='+distribution.version)
        for entry in distribution.files or []:
            name=str(entry).replace('\\','/')
            basename=Path(name).name.lower()
            if '.dist-info/' in name and (basename.startswith(('license','copying','notice')) or '/licenses/' in name):
                source=Path(distribution.locate_file(entry))
                if source.is_file():
                    target=licenses/package/Path(name.split('.dist-info/',1)[1])
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(source,target)
    python_license=Path(sys.base_prefix)/'LICENSE_PYTHON.txt'
    if python_license.is_file():
        licenses.mkdir(exist_ok=True)
        shutil.copy2(python_license,licenses/'CPython-LICENSE.txt')
    (app/'BUNDLED_VERSIONS.txt').write_text('\n'.join(sorted(set(versions)))+'\n',encoding='utf-8')
    if with_tex:
        source=ROOT/'runtimes'/'texlive'
        if not (source/'paperweave-runtime.json').is_file():
            raise RuntimeError('First run: python scripts/setup_compiler.py --portable')
        shutil.copytree(source,app/'runtimes'/'texlive',dirs_exist_ok=True)
    (ROOT/'build'/'latest-windows-app.txt').write_text(str(app.resolve()),encoding='utf-8')
    archive=ROOT/'dist'/'PaperWeave-Windows-portable.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as bundle:
        for path in app.rglob('*'):
            if path.is_file() and path.relative_to(app).parts[0]!='data':
                bundle.write(path,'PaperWeave/'+path.relative_to(app).as_posix())
    sha=hashlib.sha256()
    with archive.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            sha.update(chunk)
    archive.with_suffix('.zip.sha256').write_text(sha.hexdigest()+'  '+archive.name+'\n',encoding='ascii')
    print(archive,flush=True)
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--without-tex',action='store_true')
    parser.add_argument('--package-only',action='store_true')
    args=parser.parse_args();build(not args.without_tex,args.package_only)
