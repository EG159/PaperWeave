"""Prepare original artwork for the flowing translation, using displayed PDF coordinates."""
import re
from collections import defaultdict
from pathlib import Path

import pymupdf as fitz
from .pdf_render import serialized

ART = {'figure', 'table'}
CAPTION = re.compile(
    r'^\s*(?:fig(?:ure)?\.?|tab(?:le)?\.?|schema|scheme|abb\.|tabelle|figura|tabla|图|圖|表)'
    r'\s*(?:[A-Z]?\d+[A-Za-z]?|[IVX]+)(?=[\s.:：、|]|$)', re.I)


def native_box(page, block):
    """Match a caption or prose paragraph by its first and last printed words."""
    words = block.text.strip().split()
    if len(words) < 3:
        return None
    # Native PDF blocks usually hold the entire paragraph, including wrapped lines.
    norm = lambda s: ''.join(c for c in s.casefold() if c.isalnum())
    text = norm(block.text)
    matches = [fitz.Rect(b[:4]) * page.rotation_matrix for b in page.get_text('blocks')
               if b[6] == 0 and norm(b[4]) == text]
    if len(matches) == 1:
        return matches[0]
    first = page.search_for(' '.join(words[:5]))
    last = page.search_for(' '.join(words[-5:]))
    if not first or not last:
        return None
    # A hit may wrap. Reject repeated occurrences far from the predicted block.
    spans = [rect * page.rotation_matrix for rect in first + last]
    if block.bbox:
        predicted = fitz.Rect(block.bbox)
        limit = predicted + (-38, -55, 38, 55)
        if any(not rect.intersects(limit) for rect in spans):
            return None
    rect = fitz.Rect(spans[0])
    for span in spans[1:]:
        rect |= span
    if block.bbox:  # head and tail alone need not reach either column edge
        rect.x0 = min(rect.x0, block.bbox[0])
        rect.x1 = max(rect.x1, block.bbox[2])
    return rect


def caption_index(blocks, index, claimed):
    art = blocks[index]
    for offset in ((1, -1) if art.kind == 'figure' else (-1, 1)):
        pos = index + offset
        if not 0 <= pos < len(blocks) or pos in claimed:
            continue
        block = blocks[pos]
        if block.kind == 'caption':
            return pos
        # Legacy extractions label captions as prose. Prefer the conventional side
        # and reject sentences such as "Figure 1 shows ...".
        match = CAPTION.match(block.text)
        if block.kind == 'text' and match:
            rest = block.text[match.end():].lstrip()
            table = match[0].lstrip().casefold().startswith(('tab', '表'))
            if table == (art.kind == 'table') and not re.match(
                    r'^(?:shows?|draws?|illustrates?|lists?|summari[sz]es?|reports?|presents?|compares?)\b', rest, re.I):
                return pos
    return None


def art_region(page, blocks, index, captions):
    block = blocks[index]
    images = [fitz.Rect(i['bbox']) * page.rotation_matrix for i in page.get_image_info()]
    predicted = fitz.Rect(block.bbox) if block.bbox else None
    if predicted is None:
        candidates = images if block.kind == 'figure' else [
            fitz.Rect(t.bbox) * page.rotation_matrix for t in page.find_tables().tables]
        if len(candidates) != 1 or sum(b.kind == block.kind for b in blocks) != 1:
            return None
        predicted = candidates[0]
    predicted &= page.rect
    if predicted.width < 2 or predicted.height < 2:
        return None
    # Recover artwork beyond slightly short predicted boxes. Bound the search by
    # adjacent native prose, so a figure's title or a table's top rule can be included.
    margin_x = min(35, predicted.width * .12)
    margin_y = min(65, max(22, predicted.height * .65))
    window = (predicted + (-margin_x, -margin_y, margin_x, margin_y)) & page.rect
    for direction in (-1, 1):
        for i in range(index + direction, len(blocks) if direction == 1 else -1, direction):
            neighbor = blocks[i]
            rect = native_box(page, neighbor) if neighbor.kind not in ART else None
            if rect is None and neighbor.bbox:
                rect = fitz.Rect(neighbor.bbox)
            if rect is None or rect.x0 >= predicted.x1 or rect.x1 <= predicted.x0:
                continue
            if direction == -1 and rect.y1 < predicted.y0 + predicted.height * .25:
                window.y0 = max(window.y0, rect.y1 + .5)
            if direction == 1 and rect.y0 > predicted.y1 - predicted.height * .25:
                window.y1 = min(window.y1, rect.y0 - .5)
            break
    if window.width < 2 or window.height < 2:
        return None
    # Trim surrounding white space from the actual rendered page. This also works
    # for vector diagrams, scanned tables, rotated pages and annotation appearances.
    from PIL import ImageChops
    pix = page.get_pixmap(clip=window, colorspace=fitz.csGRAY)
    raster = pix.pil_image()
    ink = ImageChops.invert(raster).point(lambda v: 255 if v > 24 else 0).getbbox()
    if ink is None:
        return None
    rect = fitz.Rect(pix.x+ink[0], pix.y+ink[1], pix.x+ink[2], pix.y+ink[3])
    if captions is not None:
        cap = blocks[captions]
        cap_rect = native_box(page, cap) or (fitz.Rect(cap.bbox) if cap.bbox else None)
        if cap_rect is not None and (rect + (-30,-40,30,40)).intersects(cap_rect):
            rect |= cap_rect
            return (rect + (-2,-2,2,2)) & page.rect, True
    return (rect + (-2,-2,2,2)) & page.rect, False


@serialized
def prepare_artwork(document, original: Path, directory: Path):
    """Build self-contained original floats. Return the translation input and a crop audit."""
    prepared = document.model_copy(deep=True)
    by_page = defaultdict(list)
    for block in prepared.blocks:
        by_page[block.page].append(block)
    skip, records = set(), []
    assets = directory / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    with fitz.open(original) as pdf:
        for number, blocks in by_page.items():
            page = pdf[number - 1]
            claimed = set()
            for index, block in enumerate(blocks):
                if block.kind not in ART:
                    continue
                caption = caption_index(blocks, index, claimed)
                region = art_region(page, blocks, index, caption)
                rect, includes_caption = region or (page.rect, True)
                if caption is not None:
                    claimed.add(caption)
                    block.text = '' if includes_caption else blocks[caption].text
                    skip.add(blocks[caption].id)
                else:
                    block.text = ''
                name = f'original-{block.id}.png'
                scale = min(3.0, 4000/max(rect.width, rect.height))
                page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False).save(assets/name)
                block.asset = 'assets/' + name
                block.bbox = list(rect)
                records.append({'id':block.id,'page':number,'kind':block.kind,'asset':block.asset,
                                'bbox':list(rect),'full_page_fallback':region is None})
    prepared.blocks = [b for b in prepared.blocks if b.id not in skip]
    return prepared, records
