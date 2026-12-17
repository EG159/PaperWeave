"""Only validated, complete results are saved. Keys contain no API secrets."""
import hashlib
import json
from pathlib import Path


def signature(*parts):
    encoded=json.dumps(parts,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def read(path: Path, key):
    try:
        value=json.loads(path.read_text(encoding='utf-8'))
        return value['result'] if value['key']==key else None
    except (OSError,ValueError,KeyError,TypeError):
        return None


def write(path: Path, key, result):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'key':key,'result':result},ensure_ascii=False),encoding='utf-8')
    temporary.replace(path)
