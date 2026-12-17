"""MuPDF stays on one thread; only API/Pillow work runs concurrently."""
import hashlib
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from pathlib import Path
import fitz
from PIL import Image
from pydantic import ValidationError
from . import checkpoints
from .native_math import scientific_notation_evidence, restore_scientific_notation
from .models import Block,Document,PageResult
from .providers import Providers,ProviderError
from .prompts import PAGE
from .pipeline_utils import dump
from .pdf_render import PDF_LOCK


def figure_rect(page, bbox):
    predicted = fitz.Rect(bbox)
    candidates = []
    for image in page.get_image_info():
        native = fitz.Rect(image['bbox']) * page.rotation_matrix
        overlap = (predicted & native).get_area()
        union = predicted.get_area() + native.get_area() - overlap
        if union and overlap / union >= .65:
            candidates.append(native)
    return list(candidates[0]) if len(candidates) == 1 else bbox


def crop(page,bbox,destination: Path):
    rect=fitz.Rect(bbox)&page.rect
    if rect.is_empty or rect.width<2 or rect.height<2:
        raise ValueError('Invalid figure region')
    scale=min(2,2400/max(rect.width,rect.height))
    page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=rect,alpha=False).save(destination)


def split_row(image):
    """Choose the least ink near the middle instead of cutting blindly through a formula."""
    gray=image.convert('L')
    thumbnail=gray.resize((min(400,gray.width),gray.height))
    pixels=thumbnail.load();middle=gray.height/2
    candidates=range(int(gray.height*.36),int(gray.height*.64))
    def score(row):
        ink=sum(pixels[x,row]<235 for x in range(thumbnail.width))/thumbnail.width
        return ink+abs(row-middle)/gray.height*.015
    return min(candidates,key=score)


def parse_page(raw):
    try:
        return PageResult.model_validate(raw)
    except ValidationError as exc:
        # Coordinates position figure crops. A bad optional text coordinate
        # must not discard otherwise valid equations, tables or paragraphs.
        blocks = raw.get('blocks') if isinstance(raw, dict) else None
        if not isinstance(blocks, list):
            raise
        corrected = list(blocks)
        for error in exc.errors(include_input=False):
            loc = error['loc']
            if len(loc) < 2 or loc[0] != 'blocks' or not isinstance(loc[1], int):
                raise
            index = loc[1]
            block = blocks[index]
            if not isinstance(block, dict) or block.get('kind') == 'figure' or 'bbox' not in block:
                raise
            corrected[index] = {k:v for k,v in block.items() if k != 'bbox'}
        result = PageResult.model_validate({**raw, 'blocks': corrected})
        result.issues.append('Invalid optional block coordinates were omitted; check placement against the original PDF.')
        return result


def read_page(snapshot,pages,cache,identity,number,total,provider,cancel):
    with Image.open(snapshot) as image:
        width,height=image.size
    cfg=provider.cfg

    def region(box,depth=0,branch='full'):
        cancel()
        key=checkpoints.signature(identity,number,box)
        result_path=cache/f'page-{number}-{branch}.json'
        cached=checkpoints.read(result_path,key)
        if cached is not None:
            try:
                return PageResult.model_validate(cached)
            except ValidationError:
                pass
        plan_path=result_path.with_suffix('.v2.split.json')
        plan=checkpoints.read(plan_path,key)
        source=snapshot
        if branch!='full':
            source=pages/f'page-{number}-{branch}.png'
            with Image.open(snapshot) as image:
                image.crop(box).save(source)
        if not plan:
            try:
                raw=provider.json('vision',PAGE,{'page':number,'page_count':total,
                    'task':'Reconstruct ALL content in the supplied image. All bounding boxes are relative to THIS image (0..1000).'},source)
                try:
                    parsed=parse_page(raw)
                except ValidationError as exc:
                    raise ProviderError('err.pageSchema',page=number) from exc
                if not parsed.blocks:
                    with Image.open(source) as image:
                        gray=image.convert('L')
                        pixels=gray.get_flattened_data() if hasattr(gray,'get_flattened_data') else gray.getdata()
                        if sum(value<240 for value in pixels)/max(gray.width*gray.height,1)>.002:
                            raise ProviderError('err.emptyPage',page=number)
            except ProviderError as exc:
                if exc.code not in {'err.truncated','err.invalidJson','err.pageSchema'}:
                    raise
                if depth>=cfg.page_split_depth or box[3]-box[1]<320:
                    if exc.code == 'err.pageSchema':
                        raise
                    raise ProviderError('err.pageTooDense',page=number) from exc
                with Image.open(source) as image:
                    cut=box[1]+split_row(image)
                plan={'cut':cut}
                checkpoints.write(plan_path,key,plan)
            else:
                x0,y0,x1,y1=box
                for block in parsed.blocks:
                    if block.bbox:
                        a,b,c,d=block.bbox
                        block.bbox=[(x0+a/1000*(x1-x0))/width*1000,
                            (y0+b/1000*(y1-y0))/height*1000,
                            (x0+c/1000*(x1-x0))/width*1000,
                            (y0+d/1000*(y1-y0))/height*1000]
                if parsed.blocks:
                    checkpoints.write(result_path,key,parsed.model_dump())
                return parsed
        x0,y0,x1,y1=box
        cut=plan['cut']
        top=region([x0,y0,x1,cut],depth+1,branch+'a')
        bottom=region([x0,cut,x1,y1],depth+1,branch+'b')
        combined=PageResult(blocks=top.blocks+bottom.blocks,issues=top.issues+bottom.issues+
            ['Long page was read in separate image regions; check content near the region boundary.'])
        checkpoints.write(result_path,key,combined.model_dump())
        return combined

    result=region([0,0,width,height])
    dump(pages/f'page-{number}.json',result.model_dump())
    return result


def margin_key(block):
    if block.kind not in {'text', 'heading'} or not block.bbox:
        return None
    text = ' '.join(block.text.split()).casefold()
    return text or None


def drop_repeated_margins(document):
    """Running heads and footers repeat in the page margins; they are page furniture.

    A line is only dropped when the very same margin text appears on at least
    half the pages, so an ordinary last line of prose is never touched.  The raw
    per-page model output stays in ``pages/page-N.json``.
    """
    height = (document.page_size or [595, 842])[1]
    bands, pages = {}, {}
    for block in document.blocks:
        text = margin_key(block)
        if not text:
            continue
        if block.bbox[3] <= .075 * height:
            band = 'top'
        elif block.bbox[1] >= .925 * height:
            band = 'bottom'
        else:
            continue
        bands.setdefault((band, text), set()).add(block.page)
        pages[block.id] = (band, text)
    threshold = max(2, (document.pages + 1) // 2)
    repeated = {key for key, found in bands.items() if len(found) >= threshold}
    if not repeated:
        return
    kept, removed = [], 0
    for block in document.blocks:
        key = pages.get(block.id)
        if key in repeated:
            removed += 1
            continue
        kept.append(block)
    document.blocks = kept
    document.warnings.append(
        f'{removed} running header/footer line(s) repeated in the page margins were omitted from the '
        'reconstruction; the raw page records are kept under pages/.')


def extract(pdf: Path,output: Path,provider: Providers,progress,cancel,cache_dir=None) -> Document:
    assets,pages=output/'assets',output/'pages'
    assets.mkdir(exist_ok=True);pages.mkdir(exist_ok=True)
    cache=cache_dir or output/'checkpoints'
    digest=hashlib.sha256(pdf.read_bytes()).hexdigest()
    identity=checkpoints.signature('page-v3',digest,provider.cfg.api_base_url,provider.cfg.api_model,PAGE,provider.cfg.reasoning_effort)
    with PDF_LOCK,fitz.open(pdf) as source:
        total=len(source)
        document=Document(pages=total,engine='vision-api',
            page_size=[source[0].rect.width,source[0].rect.height] if total else None)
        snapshots=[]
        for index,page in enumerate(source):
            cancel()
            snapshot=pages/f'page-{index+1}.png'
            if not snapshot.exists():
                scale=min(2,2400/max(page.rect.width,page.rect.height))
                page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).save(snapshot)
            snapshots.append(snapshot)
    results={};completed=0;next_page=0;failure=None
    # Limit scheduled work: a failed page does not launch the rest of a long paper.
    with ThreadPoolExecutor(max_workers=provider.cfg.page_concurrency,thread_name_prefix='page-api') as executor:
        pending={}
        def submit():
            nonlocal next_page
            future=executor.submit(read_page,snapshots[next_page],pages,cache,identity,next_page+1,total,provider,cancel)
            pending[future]=next_page;next_page+=1
        for _ in range(min(provider.cfg.page_concurrency,total)):
            submit()
        while pending:
            cancel()
            finished,_=wait(pending,timeout=.25,return_when=FIRST_COMPLETED)
            for future in finished:
                index=pending.pop(future)
                try:
                    results[index]=future.result()
                except Exception as exc:
                    failure=failure or exc
                completed+=1
                progress(8+int(37*len(results)/total),'stage.reading',page=len(results),total=total)
            while not failure and next_page<total and len(pending)<provider.cfg.page_concurrency:
                submit()
        if failure:
            raise failure
    with PDF_LOCK,fitz.open(pdf) as source:
        evidence=[entry for page in source for entry in scientific_notation_evidence(page)]
        for index,page in enumerate(source):
            result=results[index]
            document.warnings.extend(f'Page {index+1}: {issue}' for issue in result.issues)
            if not result.blocks:
                pixels=page.get_pixmap(matrix=fitz.Matrix(.2,.2),colorspace=fitz.csGRAY,alpha=False)
                if sum(value<240 for value in pixels.samples)/max(len(pixels.samples),1)>.002:
                    raise ProviderError('err.emptyPage',page=index+1)
                continue
            for number,item in enumerate(result.blocks):
                block_id=f'p{index+1}-b{number}';bbox=None;asset=None
                if item.bbox:
                    x0,y0,x1,y1=item.bbox
                    bbox=[x0/1000*page.rect.width,y0/1000*page.rect.height,x1/1000*page.rect.width,y1/1000*page.rect.height]
                if item.kind=='figure':
                    if bbox:
                        bbox=figure_rect(page,bbox)
                        filename=f'{block_id}.png'
                        try:
                            crop(page,bbox,assets/filename);asset=f'assets/{filename}'
                        except ValueError:
                            pass
                    if not asset:
                        document.warnings.append(f'{block_id}: Missing figure coordinates; a compile-safe placeholder was inserted.')
                if item.kind=='text':
                    item.text=restore_scientific_notation(item.text,evidence)
                document.blocks.append(Block(id=block_id,page=index+1,kind=item.kind,text=item.text,bbox=bbox,asset=asset,level=item.level,cells=item.cells))
        if not document.blocks:
            raise ProviderError('err.noContent')
        drop_repeated_margins(document)
        document.title=next((b.text for b in document.blocks if b.kind=='heading'),'Reconstructed article')
        return document
