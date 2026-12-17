import base64
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import fitz
from babel import Locale, localedata, UnknownLocaleError
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Request, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from . import __version__
from .config import ASSET_ROOT, settings
from .models import JobOptions
from .store import Store
from .pipeline import run_job
from .providers import Providers, ProviderError, parse_json
from .preferences import APISettings, load_preferences, save_preferences
from .i18n import system_language, get_bundle
from .tex_runtime import compiler_path
from .pdf_render import PDF_LOCK,information,page_image,comparison_map

load_preferences(settings)
store = Store(settings.data_dir.resolve())
settings.jobs_dir.mkdir(parents=True, exist_ok=True)
pool = ThreadPoolExecutor(max_workers=settings.max_workers, thread_name_prefix='paper-worker')
submission_lock = threading.RLock()


@asynccontextmanager
async def lifespan(app):
    store.recover()
    yield
    pool.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title='PaperWeave · Vision API to LaTeX', lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost','[::1]','testserver'])


def fail(status, key, **params):
    raise HTTPException(status, {'key':key,'params':params})


@app.exception_handler(ProviderError)
async def provider_error(request, exc):
    return JSONResponse({'detail':exc.message()},status_code=422)


@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    code='err.options'
    for item in exc.errors():
        text=str(item.get('ctx',{}).get('error',''))
        if text in {'err.settingsUrl','err.apiMissing'}:
            code=text
        elif 'file' in item.get('loc',()):
            code='err.pdfSelect'
    return JSONResponse({'detail':{'key':code,'params':{}}},status_code=422)


@app.middleware('http')
async def local_security(request: Request, call_next):
    if request.method not in {'GET','HEAD','OPTIONS'}:
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/')!=str(request.base_url).rstrip('/'):
            return JSONResponse({'detail':{'key':'err.origin','params':{}}},status_code=403)
    response=await call_next(request)
    response.headers.update({'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})
    response.headers.setdefault('Cache-Control','no-store')
    return response


def get_job(job_id):
    try:
        if str(uuid.UUID(job_id)) != job_id:
            raise ValueError()
    except ValueError:
        fail(404,'err.jobMissing')
    job=store.get(job_id)
    if not job:
        fail(404,'err.jobMissing')
    return job


@app.get('/api/config')
def configuration():
    return {'name':'PaperWeave','version':__version__,'mode':'local','api_configured':settings.api_configured,
        'api_base_url':settings.api_base_url,'api_model':settings.api_model,'has_key':bool(settings.api_key),
        'api_json_mode':settings.api_json_mode,'ui_language':settings.ui_language,'system_locale':system_language(),
        'compiler_available':bool(compiler_path(settings.latex_command)),'max_upload_mb':settings.max_upload_mb,
        'max_pages':settings.max_pages,'max_workers':settings.max_workers,'reasoning_effort':settings.reasoning_effort,
        'model_max_tokens':settings.model_max_tokens,'page_concurrency':settings.page_concurrency}


@app.post('/api/settings')
def change_settings(value: APISettings):
    with submission_lock:
        if store.active_count():
            fail(409,'err.settingsBusy')
        if not value.key.strip() and not settings.api_key:
            fail(422,'err.apiMissing')
        settings.api_base_url=value.base_url
        settings.api_model=value.model
        if value.key.strip():
            settings.api_key=value.key.strip()
        settings.api_json_mode=value.json_mode
        settings.reasoning_effort=value.reasoning_effort
        settings.model_max_tokens=value.max_tokens
        settings.page_concurrency=value.concurrency
        save_preferences(settings)
    return configuration()


@app.get('/api/languages')
def languages(locale: str='en'):
    try:
        display=Locale.parse(locale.replace('-','_'))
    except (ValueError,UnknownLocaleError):
        display=Locale.parse('en')
    result=[]
    for code in localedata.locale_identifiers():
        if '_' not in code and code!='root':
            language=Locale.parse(code)
            result.append({'code':code,'name':language.get_display_name(display) or language.get_display_name('en') or code,
                'native':language.get_display_name(language) or code})
    # Script/region distinctions matter, particularly Simplified vs Traditional Chinese.
    for code in ['zh-Hans','zh-Hant','pt-BR','pt-PT','en-US','en-GB','sr-Latn']:
        language=Locale.parse(code,sep='-')
        result.append({'code':code,'name':language.get_display_name(display),'native':language.get_display_name(language)})
    return sorted(result,key=lambda value:value['name'] or value['code'])


class LanguageRequest(BaseModel):
    locale: str=Field('auto',max_length=40)


@app.get('/api/i18n')
def interface_bundle(locale: str|None=None):
    return get_bundle(settings,locale or settings.ui_language)


@app.post('/api/i18n')
def change_language(value: LanguageRequest):
    return get_bundle(settings,value.locale,generate=True,persist=True)


def require_api_configured():
    if not settings.api_configured:
        fail(422,'err.apiMissing')


@app.post('/api/jobs',status_code=202)
def create_job(file: UploadFile=File(...),options: str=Form('{}')):
    try:
        parsed=JobOptions.model_validate_json(options)
    except ValueError:
        fail(422,'err.options')
    require_api_configured()
    with submission_lock:
        if store.active_count()>=settings.max_pending_jobs:
            fail(429,'err.queueFull')
        job_id=str(uuid.uuid4());root=settings.jobs_dir/job_id;root.mkdir()
        try:
            destination=root/'original.pdf';size=0
            with destination.open('wb') as stream:
                while chunk:=file.file.read(1024*1024):
                    size+=len(chunk)
                    if size>settings.max_upload_mb*1024*1024:
                        fail(413,'err.uploadSize',size=settings.max_upload_mb)
                    stream.write(chunk)
            with destination.open('rb') as stream:
                header=stream.read(1024)
            if not size or not header.lstrip().startswith(b'%PDF-'):
                fail(422,'err.pdfInvalid')
            try:
                with PDF_LOCK,fitz.open(destination) as pdf:
                    if pdf.needs_pass:
                        fail(422,'err.pdfEncrypted')
                    if not 1<=len(pdf)<=settings.max_pages:
                        fail(422,'err.pdfPages',pages=settings.max_pages)
            except (fitz.FileDataError,RuntimeError):
                fail(422,'err.pdfInvalid')
            filename=(file.filename or 'paper.pdf').replace('\\','/').split('/')[-1][:200]
            store.create(job_id,filename,parsed.model_dump())
            pool.submit(run_job,job_id,settings.model_copy(deep=True),store)
            return store.get(job_id)
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            store.delete(job_id)
            raise
        finally:
            file.file.close()


@app.get('/api/jobs')
def list_jobs():
    return store.list()


@app.get('/api/jobs/{job_id}')
def job_detail(job_id: str):
    return get_job(job_id)


@app.post('/api/jobs/{job_id}/cancel')
def cancel_job(job_id: str):
    with submission_lock:
        job=get_job(job_id)
        if job['status'] not in {'queued','running','cancel_requested'}:
            fail(409,'err.jobFinished')
        store.update(job_id,status='cancel_requested',stage='stage.cancelling')
    return get_job(job_id)


@app.post('/api/jobs/{job_id}/retry',status_code=202)
def retry_job(job_id: str):
    with submission_lock:
        job=get_job(job_id)
        if job['status'] in {'queued','running','cancel_requested'}:
            fail(409,'err.jobActive')
        require_api_configured()
        JobOptions.model_validate(job['options'])
        if store.active_count()>=settings.max_pending_jobs:
            fail(429,'err.queueFull')
        root=settings.jobs_dir/job_id
        for stale in ('output', 'previews'):
            if (root / stale).exists():
                shutil.rmtree(root / stale, ignore_errors=True)
        (root/'result.zip').unlink(missing_ok=True)
        store.update(job_id,status='queued',progress=0,stage='stage.queued',error=None,result=None)
        pool.submit(run_job,job_id,settings.model_copy(deep=True),store)
    return get_job(job_id)


@app.delete('/api/jobs/{job_id}')
def delete_job(job_id: str):
    with submission_lock:
        if get_job(job_id)['status'] in {'queued','running','cancel_requested'}:
            fail(409,'err.jobActive')
        root=(settings.jobs_dir/job_id).resolve()
        if root.parent!=settings.jobs_dir.resolve():
            fail(400,'err.jobMissing')
        shutil.rmtree(root,ignore_errors=True);store.delete(job_id)
    return {'deleted':True}


@app.get('/api/jobs/{job_id}/files/{name}')
def download(job_id: str,name: str):
    job=get_job(job_id)
    paths={'result.zip':'result.zip','original.pdf':'original.pdf','source.pdf':'output/source/main.pdf',
        'complete.pdf':'output/translated/main.pdf','translation.pdf':'output/translation.pdf','report.json':'output/report.json',
        'document.json':'output/document.json','README.md':'output/README.md'}
    if name not in paths:
        fail(404,'err.fileMissing')
    if name!='original.pdf' and job['status'] not in {'completed','partial'}:
        fail(409,'err.notReady')
    path=settings.jobs_dir/job_id/paths[name]
    if not path.is_file():
        fail(404,'err.fileMissing')
    media='application/pdf' if name.endswith('.pdf') else None
    return FileResponse(path,filename=name,media_type=media,content_disposition_type='inline' if media else 'attachment')


@app.post('/api/check-services')
def check_services():
    if not settings.api_configured:
        fail(422,'err.apiMissing')
    # An actual image request, not just a /models connectivity check.
    with PDF_LOCK:
        picture=fitz.Pixmap(fitz.csRGB,fitz.IRect(0,0,16,16),0)
        picture.clear_with(255)
        image=base64.b64encode(picture.tobytes('png')).decode('ascii')
    provider=Providers(settings.model_copy(deep=True))
    try:
        response=provider.chat('vision',[{'role':'user','content':[
            {'type':'image_url','image_url':{'url':'data:image/png;base64,'+image}},
            {'type':'text','text':'This is a vision API connection test. Return only JSON: {"ok":true}.'}]}],structured=True)
    finally:
        provider.close()
    if parse_json(response).get('ok') is not True:
        raise ProviderError('err.apiSchema')
    return {'ok':True,'key':'settings.testOK'}


def preview_pdf(job_id,kind):
    job=get_job(job_id)
    choices={'original':'original.pdf','source':'output/source/main.pdf','translated':'output/translation.pdf','complete':'output/translated/main.pdf'}
    if kind not in choices:
        fail(404,'err.fileMissing')
    if kind!='original' and job['status'] not in {'completed','partial'}:
        fail(409,'err.notReady')
    path=settings.jobs_dir/job_id/choices[kind]
    if not path.is_file():
        fail(404,'err.fileMissing')
    return path


@app.get('/api/jobs/{job_id}/preview/{kind}')
def preview_info(job_id: str,kind: str):
    return information(preview_pdf(job_id,kind))


@app.get('/api/jobs/{job_id}/comparison')
def compare_pages(job_id: str):
    translated = preview_pdf(job_id,'complete')
    original = information(preview_pdf(job_id,'original'))
    target = information(translated)
    return {'original': original, 'translated': target,
            'ranges': comparison_map(translated.with_suffix('.pagemap'), original['pages'], target['pages'])}


@app.get('/api/jobs/{job_id}/preview/original/sheets/{page}.pdf')
def original_sheet(job_id: str, page: int):
    original = preview_pdf(job_id,'original')
    with PDF_LOCK, fitz.open(original) as doc:
        if not 1 <= page <= len(doc):
            fail(404,'err.fileMissing')
        with fitz.open() as sheet:
            sheet.insert_pdf(doc,from_page=page-1,to_page=page-1)
            return Response(sheet.tobytes(),media_type='application/pdf',
                            headers={'Cache-Control':'private, max-age=86400'})


@app.get('/api/jobs/{job_id}/preview/{kind}/pages/{page}')
def preview_page(job_id: str,kind: str,page: int,width: int=Query(1600,ge=640,le=2400)):
    path=preview_pdf(job_id,kind)
    try:
        image=page_image(path,settings.jobs_dir/job_id/'previews'/kind,page,width)
    except ValueError:
        fail(404,'err.fileMissing')
    return FileResponse(image,media_type='image/png',headers={'Cache-Control':'private, max-age=86400'})


app.mount('/',StaticFiles(directory=ASSET_ROOT/'static',html=True),name='web')
