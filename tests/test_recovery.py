import json
import threading
import time
from pathlib import Path
import fitz
import httpx
import pytest
from PIL import Image
from app.config import Settings
from app.extract import read_page,extract
from app.providers import ProviderError,Providers
from app.translate import translate_items


@pytest.mark.parametrize('effort,thinking,sent',[('auto','disabled',None),('none','disabled',None),('low','enabled','low'),('high','enabled','high'),('max','enabled','max')])
def test_deepseek_thinking_selection_reaches_api(monkeypatch,effort,thinking,sent):
    import app.providers as module
    original=httpx.Client;bodies=[]
    def reply(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]})
    monkeypatch.setattr(module.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(reply),**kw))
    provider=Providers(Settings(_env_file=None,api_base_url='https://api.deepseek.com',api_model='deepseek-flash',reasoning_effort=effort))
    try:
        provider.chat('vision',[])
        assert bodies[0]['thinking']=={'type':thinking}
        assert bodies[0].get('reasoning_effort')==sent
    finally:
        provider.close()


def test_truncated_page_splits_and_resumes_completed_regions(tmp_path):
    pages=tmp_path/'pages';pages.mkdir();snapshot=pages/'page-1.png'
    Image.new('RGB',(800,1200),'white').save(snapshot)
    class Model:
        cfg=Settings(_env_file=None)
        calls=[];failed=False
        def json(self,service,system,payload,image):
            self.calls.append(image.stem)
            if image==snapshot:
                raise ProviderError('err.truncated')
            if image.stem.endswith('fullb') and not self.failed:
                self.failed=True
                raise ProviderError('err.apiConnection')
            return {'blocks':[{'kind':'text','text':'bottom' if image.stem.endswith('b') else 'top','bbox':[0,0,1000,1000]}],'issues':[]}
    model=Model();cache=tmp_path/'checkpoints'
    with pytest.raises(ProviderError,match='err.apiConnection'):
        read_page(snapshot,pages,cache,'test-id',1,1,model,lambda:None)
    model.calls=[]
    result=read_page(snapshot,pages,cache,'test-id',1,1,model,lambda:None)
    assert model.calls==['page-1-fullb']
    assert [b.text for b in result.blocks]==['top','bottom']
    assert result.blocks[0].bbox[3]==pytest.approx(result.blocks[1].bbox[1])
    model.calls=[]
    read_page(snapshot,pages,cache,'test-id',1,1,model,lambda:None)
    assert not model.calls


def test_page_requests_overlap_but_outputs_keep_original_order(sample_pdf,tmp_path):
    two=tmp_path/'two.pdf'
    with fitz.open(sample_pdf) as source,fitz.open() as output:
        output.insert_pdf(source);output.insert_pdf(source);output.save(two)
    class Model:
        cfg=Settings(_env_file=None,page_concurrency=2)
        active=0;peak=0;lock=threading.Lock()
        def json(self,service,system,payload,image):
            with self.lock:
                self.active+=1;self.peak=max(self.peak,self.active)
            time.sleep(.1 if payload['page']==1 else .02)
            with self.lock:
                self.active-=1
            return {'blocks':[{'kind':'text','text':str(payload['page'])}],'issues':[]}
    model=Model();output=tmp_path/'output';output.mkdir()
    doc=extract(two,output,model,lambda *a,**kw:None,lambda:None)
    assert model.peak==2 and [b.text for b in doc.blocks]==['1','2']


def test_reviews_are_batched_and_translated_results_resume(tmp_path):
    class Model:
        cfg=Settings(_env_file=None)
        cache_dir=tmp_path
        calls=[]
        def json(self,service,system,payload):
            self.calls.append(payload)
            if 'items' in payload:
                return {'translations':[{'id':item['id'],'text':'translated '+item['text']} for item in payload['items']]}
            return {'reviews':[{'id':item['id'],'text':item['translation'],'issues':[]} for item in payload['drafts']]}
    model=Model();items=[{'id':str(i),'text':'Text '+str(i)} for i in range(12)];audit=[]
    first=translate_items(items,'fr','',model,lambda:None,audit)
    assert len(model.calls)==2 and len(audit)==12
    second_audit=[]
    assert translate_items(items,'fr','',model,lambda:None,second_audit)==first
    assert len(model.calls)==2 and len(second_audit)==12


def test_nonblank_empty_region_is_never_accepted_or_cached(tmp_path):
    pages=tmp_path/'pages';pages.mkdir();snapshot=pages/'page-1.png'
    Image.new('RGB',(800,1200),'black').save(snapshot)
    class Model:
        cfg=Settings(_env_file=None)
        def json(self,service,system,payload,image):
            if image==snapshot:
                raise ProviderError('err.truncated')
            return {'blocks':[],'issues':[]}
    with pytest.raises(ProviderError,match='err.emptyPage'):
        read_page(snapshot,pages,tmp_path/'checkpoints','test',1,1,Model(),lambda:None)
    assert not (tmp_path/'checkpoints/page-1-full.json').exists()

def test_optional_text_bbox_on_page_footer_preserves_content():
    from app.extract import parse_page
    result=parse_page({'blocks':[{'kind':'text','text':'12','bbox':[490,1035,510,1055]},
                                 {'kind':'equation','text':'x^2','bbox':[10,20,80,90]}]})
    assert result.blocks[0].text=='12' and result.blocks[0].bbox is None
    assert result.blocks[1].bbox==[10,20,80,90] and result.issues


def test_invalid_figure_coordinates_retry_regions(tmp_path):
    snapshot=tmp_path/'page-1.png'
    Image.new('RGB',(800,1200),'white').save(snapshot)
    class Model:
        cfg=Settings(_env_file=None)
        def json(self,service,system,payload,image):
            if image==snapshot:
                return {'blocks':[{'kind':'figure','bbox':[5,8,100,1100]}]}
            return {'blocks':[{'kind':'figure','bbox':[10,10,990,990]}]}
    result=read_page(snapshot,tmp_path,tmp_path/'cache','id',1,1,Model(),lambda:None)
    assert len(result.blocks)==2 and result.blocks[0].bbox[3]<result.blocks[1].bbox[1]

def test_table_blank_cells_keep_row_and_column_positions():
    from app.extract import parse_page
    rows = [['Method', 'MAE', 'RMSE'], ['Group A', None, None], [None, '0.00', '2e-3']]
    result = parse_page({'blocks': [{'kind': 'table', 'cells': rows}]})
    assert result.blocks[0].cells == [rows[0], ['Group A', '', ''], ['', '0.00', '2e-3']]
    with pytest.raises(ValueError):
        parse_page({'blocks': [{'kind': 'table', 'cells': [None]}]})



def test_only_printed_superscript_with_matching_context_is_restored():
    from app.native_math import scientific_notation_evidence,restore_scientific_notation
    class Page:
        def get_text(self,*args,**kwargs):
            return {'blocks':[{'lines':[{'spans':[{'text':'dataset of 2 x 10'}, {'text':'7','flags':1},
                                                   {'text':' hybrid DFT calculations'}]}]}]}
    evidence=scientific_notation_evidence(Page())
    for token in ['107','10^7']:
        assert restore_scientific_notation('dataset of 2 x '+token+' hybrid DFT calculations',evidence)==r'dataset of $2 \times 10^{7}$ hybrid DFT calculations'
    assert restore_scientific_notation('different 2 x 107 samples',evidence)=='different 2 x 107 samples'


def test_visual_review_repairs_numeric_disagreement(tmp_path):
    from app.translate import translate_items
    class Model:
        def json(self,service,prompt,payload,image=None):
            if 'items' in payload:
                return {'translations':[{'id':'a','text':'25 个样本'}]}
            assert image==tmp_path/'p.png'
            return {'reviews':[{'id':'a','text':'24 个样本' if 'issues' in payload['drafts'][0] else '25 个样本','issues':[]}]}
    audit=[]
    assert translate_items([{'id':'a','text':'24 samples'}],'zh','',Model(),lambda:None,audit,tmp_path/'p.png')=={'a':'24 个样本'}
    assert not audit[0]['issues']

def test_invalid_json_response_retried_before_failing(monkeypatch):
    from app.providers import Providers,ProviderError
    from app.config import Settings
    calls=[]
    def chat(self,*args,**kwargs):
        calls.append(args)
        return '{"value":' if len(calls)==1 else '{"value":42}'
    monkeypatch.setattr(Providers,'chat',chat)
    provider=Providers(Settings(_env_file=None))
    assert provider.json('translation','test',{})=={'value':42}
    assert len(calls)==2
    provider.close()

def test_review_cannot_drop_protected_formula_and_url(tmp_path):
    from app.translate import translate_items
    class Model:
        cfg=Settings(_env_file=None)
        cache_dir=tmp_path
        def json(self,service,prompt,payload):
            if 'items' in payload:
                assert payload['items'][0]['text']=='See [[PW_0]] at [[PW_1]]'
                return {'translations':[{'id':'x','text':'见 [[PW_0]]，链接 [[PW_1]]'}]}
            return {'reviews':[{'id':'x','text':'见 [[PW_0]]','issues':[]}]}
    audit=[]
    result=translate_items([{'id':'x','text':'See $x^2$ at https://example.org'}],
                           'zh','',Model(),lambda:None,audit)
    assert result['x']=='见 $x^2$，链接 https://example.org'
    assert audit[0]['review']=='draft_only' and not list(tmp_path.glob('*.json'))


def test_broken_single_segment_does_not_discard_other_translation(tmp_path):
    from app.translate import translate_items
    class Model:
        cfg=Settings(_env_file=None)
        cache_dir=tmp_path
        def json(self,service,prompt,payload):
            if 'items' in payload:
                if any(i['id']=='bad' for i in payload['items']):
                    raise ProviderError('err.invalidJson')
                return {'translations':[{'id':'good','text':'成功'}]}
            return {'reviews':[{'id':'good','text':'成功','issues':[]}]}
    audit=[]
    items=[{'id':'bad','text':'Original'},{'id':'good','text':'Success'}]
    result=translate_items(items,'zh','',Model(),lambda:None,audit)
    assert result=={'bad':'Original','good':'成功'}
    assert audit[0]['review']=='source_retained' and len(list(tmp_path.glob('*.json')))==1
