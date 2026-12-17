import json
import shutil
import uuid
import httpx
import pytest
from app.config import Settings
from app.providers import Providers,ProviderError,parse_json
from app.store import Store
from app.pipeline import run_job


def test_single_api_handles_images_text_and_retries_without_ocr_parameters(monkeypatch):
    import app.providers as module
    original=httpx.Client;requests=[]
    def handle(request):
        body=json.loads(request.content);requests.append(body)
        assert str(request.url)=='https://model.example/v1/chat/completions'
        assert body['model']=='vision' and 'vllm_xargs' not in body and 'skip_special_tokens' not in body
        assert request.headers['Authorization']=='Bearer test'
        return httpx.Response(503) if len(requests)==1 else httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]})
    monkeypatch.setattr(module.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handle),**kw));monkeypatch.setattr(module.time,'sleep',lambda _:None)
    cfg=Settings(_env_file=None,api_base_url='https://model.example/v1',api_key='test',api_model='vision')
    assert Providers(cfg).chat('vision',[],structured=True)=='{"ok":true}'
    assert requests[0]['response_format']=={'type':'json_object'}


def test_truncation_and_bad_json_are_not_accepted(monkeypatch):
    import app.providers as module
    original=httpx.Client
    transport=httpx.MockTransport(lambda _:httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'partial'}}]}))
    monkeypatch.setattr(module.httpx,'Client',lambda **kw:original(transport=transport,**kw))
    with pytest.raises(ProviderError,match='err.truncated'):
        Providers(Settings(_env_file=None,api_base_url='https://model.example/v1',api_model='vision')).chat('translation',[])
    with pytest.raises(ProviderError):
        parse_json('not JSON')


def test_rate_limit_respects_retry_after_header(monkeypatch):
    import app.providers as module
    original = httpx.Client
    sleeps = []
    calls = 0

    def handle(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={'Retry-After': '7'})
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}}]})

    monkeypatch.setattr(module.httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(module.time, 'sleep', sleeps.append)
    cfg = Settings(_env_file=None, api_base_url='https://model.example/v1', api_key='test', api_model='vision')
    assert Providers(cfg).chat('vision', [], structured=True) == '{"ok":true}'
    assert sleeps == [7.0]


def test_cancelled_queue_item_never_makes_a_model_call(sample_pdf,tmp_path,monkeypatch):
    cfg=Settings(_env_file=None,data_dir=tmp_path/'runtime');store=Store(cfg.data_dir);job_id=str(uuid.uuid4())
    root=cfg.jobs_dir/job_id;root.mkdir(parents=True);shutil.copy2(sample_pdf,root/'original.pdf');store.create(job_id,'fixture.pdf',{})
    store.update(job_id,status='cancel_requested')
    monkeypatch.setattr(Providers,'json',lambda *a,**kw:pytest.fail('Cancelled task called a model'))
    run_job(job_id,cfg,store)
    assert store.get(job_id)['status']=='cancelled' and not (root/'result.zip').exists()
