import time
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.store import Store
import app.main as main


@pytest.fixture
def client(tmp_path,monkeypatch,mock_model):
    cfg=Settings(_env_file=None,data_dir=tmp_path/'data',latex_command='nonexistent-xelatex',api_base_url='http://mock/v1',api_model='vision',api_key='private-test-key')
    cfg.jobs_dir.mkdir(parents=True);monkeypatch.setattr(main,'settings',cfg);monkeypatch.setattr(main,'store',Store(cfg.data_dir))
    executor=ThreadPoolExecutor(max_workers=1);monkeypatch.setattr(main,'pool',executor)
    with TestClient(main.app) as value:
        yield value
    executor.shutdown(wait=True)


def wait_for_job(client,job_id):
    for _ in range(100):
        job=client.get(f'/api/jobs/{job_id}').json()
        if job['status'] not in {'queued','running'}:
            return job
        time.sleep(.05)
    pytest.fail('Task timed out')


def test_config_does_not_expose_keys_and_languages_include_scripts(client):
    assert client.get('/').status_code==200
    result=client.get('/api/config')
    assert result.json()['api_configured']
    assert 'private-test-key' not in result.text and 'ocr_configured' not in result.text
    languages=client.get('/api/languages?locale=zh-Hans').json()
    assert len(languages)>300 and {'zh-Hans','zh-Hant'}<={v['code'] for v in languages}


def test_upload_download_retry_delete(client,sample_pdf):
    response=client.post('/api/jobs',files={'file':('../../paper.pdf',sample_pdf.read_bytes(),'application/pdf')})
    assert response.status_code==202,response.text
    job_id=response.json()['id'];job=wait_for_job(client,job_id)
    assert job['filename']=='paper.pdf' and job['status']=='partial',job
    assert client.get(f'/api/jobs/{job_id}/files/result.zip').status_code==200
    assert client.get(f'/api/jobs/{job_id}/files/translation.pdf').status_code==404
    assert client.get(f'/api/jobs/{job_id}/files/preferences.json').status_code==404
    assert client.post(f'/api/jobs/{job_id}/retry').status_code==202
    wait_for_job(client,job_id)
    assert client.delete(f'/api/jobs/{job_id}').status_code==200
    assert client.get(f'/api/jobs/{job_id}').status_code==404


def test_settings_save_without_restart_and_secret_is_retained(client):
    result=client.post('/api/settings',json={'base_url':'https://model.example/v1','model':'vision-test','key':'saved-secret','json_mode':False})
    assert result.status_code==200 and 'saved-secret' not in result.text
    assert result.json()['api_model']=='vision-test'
    result=client.post('/api/settings',json={'base_url':'https://model.example/v1','model':'vision-new','key':''})
    assert result.status_code==200 and main.settings.api_key=='saved-secret'
    from app.preferences import load_preferences
    restored=Settings(_env_file=None,data_dir=main.settings.data_dir);load_preferences(restored)
    assert restored.api_key=='saved-secret' and restored.api_model=='vision-new'


def test_bad_files_unconfigured_api_and_cross_origin_requests(client,monkeypatch):
    assert client.post('/api/jobs',files={'file':('bad.pdf',b'not-pdf')}).status_code==422
    assert client.post('/api/check-services',headers={'Origin':'https://untrusted.example'}).status_code==403
    assert client.get('/api/config',headers={'Host':'evil.example'}).status_code==400
    monkeypatch.setattr(main.settings,'api_key','')
    response=client.post('/api/jobs',files={'file':('bad.pdf',b'%PDF-x')})
    assert response.json()['detail']['key']=='err.apiMissing'


def test_ui_language_is_separate_from_document_language(client):
    result=client.post('/api/i18n',json={'locale':'en'})
    assert result.status_code==200 and result.json()['locale']=='en'
    assert main.settings.ui_language=='en'
    result=client.post('/api/i18n',json={'locale':'zh-Hans'})
    assert result.json()['strings']['convert.start']=='开始转换'


def test_thinking_settings_persist_and_invalid_levels_are_rejected(client):
    payload={'base_url':'https://api.deepseek.com','model':'deepseek-flash','key':'','reasoning_effort':'low','max_tokens':16384,'concurrency':3}
    result=client.post('/api/settings',json=payload)
    assert result.status_code==200 and result.json()['reasoning_effort']=='low'
    assert result.json()['model_max_tokens']==16384 and result.json()['page_concurrency']==3
    from app.preferences import load_preferences
    restored=Settings(_env_file=None,data_dir=main.settings.data_dir);load_preferences(restored)
    assert restored.reasoning_effort=='low' and restored.model_max_tokens==16384
    payload['reasoning_effort']='unsupported'
    assert client.post('/api/settings',json=payload).status_code==422


def test_preview_uses_unchanged_original_page_and_rejects_invalid_pages(client,sample_pdf):
    import hashlib
    import pypdfium2 as pdfium
    from io import BytesIO
    from PIL import Image,ImageChops
    before=hashlib.sha256(sample_pdf.read_bytes()).hexdigest()
    response=client.post('/api/jobs',files={'file':('paper.pdf',sample_pdf.read_bytes(),'application/pdf')})
    job_id=response.json()['id']
    info=client.get(f'/api/jobs/{job_id}/preview/original').json()
    assert info['pages']==1
    image=client.get(f'/api/jobs/{job_id}/preview/original/pages/1?width=1200')
    assert image.status_code==200 and image.headers['content-type']=='image/png'
    with pdfium.PdfDocument(sample_pdf) as doc:
        page=doc[0]
        reference=page.render(scale=1200/page.get_width(),draw_annots=True).to_pil().convert('RGB')
    actual=Image.open(BytesIO(image.content)).convert('RGB')
    assert reference.size==actual.size
    assert ImageChops.difference(actual,reference).getbbox() is None
    assert client.get(f'/api/jobs/{job_id}/preview/original/pages/0').status_code==404
    assert client.get(f'/api/jobs/{job_id}/preview/original/pages/2').status_code==404
    assert client.get(f'/api/jobs/{job_id}/preview/original/pages/1?width=20000').status_code==422
    original=client.get(f'/api/jobs/{job_id}/files/original.pdf').content
    assert hashlib.sha256(original).hexdigest()==before

def test_original_sheet_is_native_single_page(client,sample_pdf):
    import pymupdf as fitz
    with fitz.open(sample_pdf) as doc:
        second=doc.new_page(width=330,height=500)
        second.insert_text((30,100),'Native vector page two')
        second.set_rotation(90)
        data=doc.tobytes()
        expected=second.get_pixmap().samples
    job=client.post('/api/jobs',files={'file':('two.pdf',data,'application/pdf')}).json()['id']
    url=f'/api/jobs/{job}/preview/original/sheets/'
    response=client.get(url+'2.pdf')
    assert response.headers['content-type']=='application/pdf'
    with fitz.open(stream=response.content,filetype='pdf') as sheet:
        assert len(sheet)==1 and sheet[0].rotation==90
        assert sheet[0].get_pixmap().samples==expected
        assert 'Native vector page two' in sheet[0].get_text()
    assert client.get(url+'3.pdf').status_code==404
