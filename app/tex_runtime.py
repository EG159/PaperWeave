"""Portable XeLaTeX lookup; never changes the user's global PATH."""
import os
import shutil
import hashlib
from pathlib import Path
from .config import ROOT


def runtime_alias(root):
    """TeX Live on Windows needs an ASCII installation path. Keep the bundle in place."""
    if os.name!='nt' or str(root).isascii():
        return root
    import _winapi
    candidates=[Path(os.environ.get('LOCALAPPDATA',''))/'PaperWeave'/'runtime-links',
        Path(os.environ.get('PUBLIC','C:/Users/Public'))/'PaperWeave'/'runtime-links']
    base=next((value for value in candidates if str(value).isascii() and value.is_absolute()),None)
    if base is None:
        raise RuntimeError('Cannot create an ASCII path for the portable TeX runtime.')
    base.mkdir(parents=True,exist_ok=True)
    alias=base/hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:16]
    if not alias.exists():
        try:
            _winapi.CreateJunction(str(root.resolve()),str(alias))
        except FileExistsError:
            pass
    if alias.resolve()!=root.resolve():
        raise RuntimeError('Portable TeX runtime link points to an unexpected directory.')
    return alias


def compiler_path(command='xelatex'):
    if command != 'xelatex':
        return shutil.which(command)
    root = ROOT / 'runtimes' / 'texlive'
    executable = 'xelatex.exe' if os.name == 'nt' else 'xelatex'
    if root.exists():
        search_root=runtime_alias(root)
        for path in search_root.glob(f'**/bin/*/{executable}'):
            return str(path)
    return shutil.which(command)


def compiler_environment(executable):
    environment = os.environ.copy()
    environment['PATH'] = str(Path(executable).parent) + os.pathsep + environment.get('PATH', '')
    return environment
