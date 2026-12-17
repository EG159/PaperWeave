"""Serialize MuPDF operations and render fixed-layout previews from the unchanged PDF."""
import hashlib
import threading
from functools import wraps
from pathlib import Path
import pypdfium2 as pdfium

PDF_LOCK=threading.RLock()


def serialized(function):
    @wraps(function)
    def wrapped(*args,**kwargs):
        with PDF_LOCK:
            return function(*args,**kwargs)
    return wrapped


@serialized
def information(pdf: Path):
    revision=hashlib.sha256(f'pdfium-v1:{pdf.stat().st_mtime_ns}:{pdf.stat().st_size}'.encode()).hexdigest()[:16]
    with pdfium.PdfDocument(pdf) as document:
        return {'pages':len(document),'revision':revision}


def comparison_map(path: Path, sources: int, targets: int):
    """Map each original page to a translated page interval, including legacy jobs."""
    pages = [None] * sources
    try:
        lines = path.read_text(encoding='ascii').splitlines()
    except (OSError, UnicodeError):
        return pages
    pairs = []
    legacy = []
    for line in lines:
        fields = line.split()
        modern = len(fields) == 3 and fields[0] == 'p'
        if not modern and len(fields) != 2:
            continue
        try:
            source, target = map(int, fields[-2:])
        except ValueError:
            continue
        if 1 <= source <= sources and 1 <= target <= targets:
            (pairs if modern else legacy).append((source, target))
    if not pairs:
        for i, (source, start) in enumerate(legacy):
            end = legacy[i+1][1]-1 if i+1 < len(legacy) else targets
            if start <= end:
                pages[source-1] = [start, end]
        return pages
    for source, target in pairs:
        interval = pages[source-1]
        pages[source-1] = [min(target, interval[0]), max(target, interval[1])] if interval else [target,target]
    return pages


@serialized
def page_image(pdf: Path,cache: Path,page: int,width: int):
    meta=information(pdf)
    if not 1<=page<=meta['pages']:
        raise ValueError('page range')
    destination=cache/f'{meta["revision"]}-{page}-{width}.png'
    if not destination.exists():
        cache.mkdir(parents=True,exist_ok=True)
        with pdfium.PdfDocument(pdf) as document:
            document.init_forms()
            sheet=document[page-1]
            # Tall pages cannot allocate unbounded raster buffers.
            w,h=sheet.get_size()
            scale=min(width/w,3600/h)
            temporary=destination.with_suffix('.tmp.png')
            bitmap=sheet.render(scale=scale,draw_annots=True)
            try:
                bitmap.to_pil().save(temporary)
            finally:
                bitmap.close()
            temporary.replace(destination)
    return destination
