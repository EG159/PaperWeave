"""Install a project-local TinyTeX from official, SHA-256-verified release assets."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import __version__
from app.tex_runtime import compiler_path, compiler_environment

PACKAGES = ['xetex', 'latex', 'fontspec', 'geometry', 'amsmath', 'amsfonts', 'graphics',
    'tools', 'xcolor', 'hyperref', 'polyglossia', 'bidi', 'xecjk', 'ctex', 'fandol', 'lm',
    'tex-gyre', 'unicode-math', 'booktabs', 'latexmk']


def fetch_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': f'PaperWeave/{__version__}'}), timeout=45) as response:
        return json.load(response)


def safe_extract_tar(archive, destination):
    with tarfile.open(archive) as bundle:
        # Python 3.11.8+ supports the data filter, rejecting links outside destination.
        bundle.extractall(destination, filter='data')


def install(portable=False):
    existing = compiler_path()
    incomplete = existing and Path(existing).resolve().is_relative_to(ROOT/'runtimes'/'texlive') and not (ROOT/'runtimes'/'texlive'/'paperweave-runtime.json').is_file()
    if existing and not portable and not incomplete:
        print('XeLaTeX ready:', existing, flush=True)
        return existing
    system = platform.system()
    if system not in {'Windows','Linux','Darwin'}:
        raise RuntimeError('Unsupported OS. Install XeLaTeX and rerun the launcher.')
    release = fetch_json('https://api.github.com/repos/rstudio/tinytex-releases/releases/latest')
    suffix = '.exe' if system=='Windows' else '.tar.xz'
    assets = [asset for asset in release['assets'] if asset['name'].startswith('TinyTeX-') and
        not asset['name'].startswith(('TinyTeX-0','TinyTeX-1','TinyTeX-2'))]
    os_label = {'Windows':'windows','Linux':'linux','Darwin':'darwin'}[system]
    matches = [asset for asset in assets if os_label.lower() in asset['name'].lower() and asset['name'].endswith(suffix)]
    if system=='Linux':
        architecture='arm64' if platform.machine().lower() in {'aarch64','arm64'} else 'x86_64'
        flavor='linuxmusl' if platform.libc_ver()[0]=='musl' else 'linux-'
        matches=[asset for asset in matches if architecture in asset['name'] and flavor in asset['name']]
    if not matches:
        raise RuntimeError('No compatible TinyTeX asset found. See https://github.com/rstudio/tinytex-releases/releases')
    asset = matches[0]
    digest = asset.get('digest','')
    if not digest.startswith('sha256:'):
        raise RuntimeError('The release has no SHA-256 digest; automatic execution was refused.')
    expected = digest.split(':')[1]
    cache = ROOT / 'runtimes' / 'downloads'
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / asset['name']
    def sha(path):
        result=hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                result.update(chunk)
        return result.hexdigest()
    if not archive.exists() or sha(archive) != expected:
        partial = archive.with_suffix(archive.suffix+'.part')
        print('Downloading official TinyTeX:',asset['name'],flush=True)
        with urllib.request.urlopen(asset['browser_download_url'],timeout=60) as response, partial.open('wb') as output:
            last = 0
            while chunk := response.read(1024*1024):
                output.write(chunk)
                size=output.tell()//(1024*1024)
                if size//20 > last:
                    last=size//20;print(f'  {size} MB downloaded',flush=True)
        if sha(partial)!=expected:
            raise RuntimeError('TinyTeX SHA-256 verification failed; archive was not executed.')
        partial.replace(archive)
    destination=ROOT/'runtimes'/'texlive'
    destination.mkdir(parents=True,exist_ok=True)
    current=compiler_path()
    already_extracted=current and Path(current).resolve().is_relative_to(destination)
    if not already_extracted:
        if system=='Windows':
            subprocess.run([str(archive),'-y','-bsp0','-o'+str(destination)],check=True,timeout=600)
        else:
            safe_extract_tar(archive,destination)
    binary=compiler_path()
    if not binary or not Path(binary).resolve().is_relative_to(destination):
        raise RuntimeError('TinyTeX extraction did not produce a project-local XeLaTeX.')
    bin_directory=Path(binary).parent
    tlmgr=bin_directory/('tlmgr.bat' if system=='Windows' else 'tlmgr')
    environment=compiler_environment(binary)
    # tlmgr only manages this portable tree. Global TeX installations remain untouched.
    def manage(*arguments):
        command=[str(tlmgr),*arguments]
        if system=='Windows':
            command=['cmd.exe','/c',str(tlmgr),*arguments]
        subprocess.run(command,check=True,env=environment,timeout=1200)
    manage('update','--self')
    command=[str(tlmgr),'install',*PACKAGES]
    if system=='Windows':
        # cmd handles a fixed, known .bat path; no user-provided command is interpolated.
        command=['cmd.exe','/c',str(tlmgr),'install',*PACKAGES]
    print('Preparing fonts and LaTeX packages…',flush=True)
    subprocess.run(command,check=True,env=environment,timeout=1200)
    fmtutil=bin_directory/('fmtutil-sys.exe' if system=='Windows' else 'fmtutil-sys')
    subprocess.run([str(fmtutil),'--byfmt','xelatex'],check=True,env=environment,timeout=300)
    kpsewhich=bin_directory/('kpsewhich.exe' if system=='Windows' else 'kpsewhich')
    for required in ['xelatex.fmt','fontspec.sty','xeCJK.sty','FandolSong-Regular.otf']:
        found=subprocess.run([str(kpsewhich),'--engine=xetex',required],env=environment,capture_output=True,timeout=30)
        if found.returncode or not found.stdout.strip():
            raise RuntimeError('Portable TeX validation failed: '+required)
    manifest={'distribution':'TinyTeX','release':release['tag_name'],'url':asset['browser_download_url'],
        'sha256':expected,'platform':system,'architecture':platform.machine(),'packages':PACKAGES,
        'licenses':'Licenses included inside the TeX distribution apply to each component.'}
    (destination/'paperweave-runtime.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('Portable XeLaTeX ready:',binary,flush=True)
    return binary


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--portable',action='store_true',help='Install a portable runtime even if system XeLaTeX exists')
    args=parser.parse_args()
    install(args.portable)
