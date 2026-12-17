import json
import shutil
import uuid
import zipfile
import fitz
import pytest
from app.config import Settings
from app.extract import extract
from app.latex import compile_project,write_project,safe_math
from app.models import Block, Document, PageResult
from app.pipeline import run_job
from app.providers import Providers, ProviderError
from app.store import Store
from app.translate import fidelity, split_text, translate_items
from app.tex_runtime import compiler_path


def run_fixture(sample_pdf,tmp_path,**options):
    cfg=Settings(_env_file=None,data_dir=tmp_path/'runtime',api_base_url='http://mock/v1',api_model='vision',api_key='test')
    store=Store(cfg.data_dir);job_id=str(uuid.uuid4());root=cfg.jobs_dir/job_id;root.mkdir(parents=True)
    shutil.copy2(sample_pdf,root/'original.pdf');store.create(job_id,'fixture.pdf',options)
    run_job(job_id,cfg,store)
    return root,store.get(job_id)


def test_vision_reconstruction_exports_real_images_and_compiles(sample_pdf,tmp_path,mock_model):
    root,job=run_fixture(sample_pdf,tmp_path)
    assert job['status'] in {'completed','partial'},job
    with zipfile.ZipFile(root/'result.zip') as archive:
        names=archive.namelist()
        assert {'original.pdf','source/main.tex','README.md','report.json','source/pages/page-1.json'}<=set(names)
        assert archive.read('original.pdf')==sample_pdf.read_bytes()
        assert 'source/assets/p1-b4.png' in names
        tex=archive.read('source/main.tex').decode()
        assert 'E=mc^2' in tex and 'longtable' in tex and '76.3' in tex
        assert json.loads(archive.read('document.json'))['engine']=='vision-api'
        if compiler_path():
            assert job['status']=='completed',job
            assert not job['result']['compilation']['source'].get('missing_glyphs')
            with fitz.open(stream=archive.read('source/main.pdf'),filetype='pdf') as pdf:
                assert '24 samples' in ''.join(page.get_text() for page in pdf)


def test_translated_pdf_preserves_artwork_with_legacy_options(sample_pdf,tmp_path,mock_model):
    root,job=run_fixture(sample_pdf,tmp_path,target_language='zh',translate_figures=True)
    assert job['status'] in {'completed','partial'},job
    if compiler_path():
        assert (root/'output/translation.pdf').is_file(),job
        with fitz.open(root/'output/translation.pdf') as pdf:
            assert '译文' in ''.join(page.get_text() for page in pdf)
    report=json.loads((root/'output/report.json').read_text(encoding='utf-8'))
    assert report['translation_audit'] and not report['figure_audit']
    assert {item['kind'] for item in report['artwork']} == {'figure','table'}
    assert report['human_verified'] is False


def test_model_cannot_silently_drop_a_nonblank_page(sample_pdf,tmp_path,monkeypatch):
    monkeypatch.setattr(Providers,'json',lambda *a,**kw:{'blocks':[],'issues':[]})
    with pytest.raises(ProviderError,match='err.emptyPage'):
        extract(sample_pdf,tmp_path,Providers(Settings(_env_file=None)),lambda *a,**k:None,lambda:None)


def test_invalid_figure_box_and_empty_table_rejected():
    for block in [{'kind':'figure','bbox':[0,0,1001,10]},{'kind':'figure','bbox':[0,0,float('nan'),10]},{'kind':'table','cells':[]}]:
        with pytest.raises(ValueError):
            PageResult.model_validate({'blocks':[block]})


def test_missing_image_and_unsafe_math_are_compile_safe(tmp_path):
    assert not safe_math('^^5cinput{secret}')
    document=Document(pages=1,engine='test',blocks=[Block(id='f1',page=1,kind='figure'),
        Block(id='m1',page=1,kind='equation',text=r'\input{../../secret}'),
        Block(id='m2',page=1,kind='equation',text=r'\frac{a_1}{b}+\alpha')])
    cfg=Settings(_env_file=None);path=write_project(document,tmp_path,cfg);text=path.read_text(encoding='utf-8')
    assert r'\input{../../secret}' not in text
    assert r'\IfFileExists{assets/replace-f1.png}' in text
    if compiler_path():
        assert compile_project(tmp_path,cfg)['ok']


def test_translation_ids_and_numeric_fidelity():
    class Fake:
        def json(self,service,system,payload):
            return {'translations':[{'id':'p1','text':'测试 25 个样本。'}]} if 'items' in payload else {'reviews':[{'id':'p1','text':'测试 25 个样本。','issues':[]}]}
    audit=[]
    translate_items([{'id':'p1','text':'We test 24 samples.'}],'zh','',Fake(),lambda:None,audit)
    assert audit[0]['issues']
    with pytest.raises(ProviderError):
        translate_items([{'id':'other','text':'Missing'}],'zh','',Fake(),lambda:None,[])
    assert fidelity('value $E=mc^2$ is 12%.','数值 $E=mc^3$ 为 12%。')


def test_chunks_preserve_every_character_and_math():
    text=('A sentence. Another sentence. '*300)+'$x_1 = 24$'
    assert ''.join(split_text(text))==text


def test_cjk_compile_uses_redistributable_fandol_font(tmp_path):
    if not compiler_path():
        pytest.skip('XeLaTeX not installed')
    tex=r'''\documentclass{article}
\usepackage{xeCJK}
\setCJKmainfont{FandolSong-Regular.otf}
\begin{document}
可分发字体测试。Scientific text 24 samples.
\end{document}
'''
    (tmp_path/'main.tex').write_text(tex,encoding='utf-8')
    result=compile_project(tmp_path,Settings(_env_file=None))
    assert result['ok'] and not result.get('missing_glyphs'),result
    with fitz.open(tmp_path/'main.pdf') as pdf:
        assert '可分发字体测试' in pdf[0].get_text()

def test_original_artwork_is_a_float_in_the_primary_translation(sample_pdf,tmp_path,mock_model):
    root,job=run_fixture(sample_pdf,tmp_path,target_language='zh',translate_figures=True)
    output=root/'output'
    translated=json.loads((output/'translated-document.json').read_text(encoding='utf-8'))
    tex=(output/'translated/main.tex').read_text(encoding='utf-8')
    for b in translated['blocks']:
        if b['kind'] in {'figure','table'}:
            assert (output/'translated'/b['asset']).is_file()
            assert b['asset'] in tex
            assert chr(92)+'begin{'+b['kind']+'}[!htbp]' in tex
            assert '→' not in b['text']
    if compiler_path():
        assert (output/'translation.pdf').read_bytes()==(output/'complete-translation.pdf').read_bytes()
        assert job['result']['layout_mode']=='reflow'


def test_page_map_is_only_written_for_translated_projects(tmp_path):
    document=Document(pages=1,engine='test',blocks=[Block(id='p',page=1,kind='text',text='Text.')])
    source=write_project(document,tmp_path/'source',Settings(_env_file=None))
    translated=write_project(document,tmp_path/'translated',Settings(_env_file=None),'fr')
    assert '\\newwrite\\pagemap' not in source.read_text(encoding='utf-8')
    assert '\\newwrite\\pagemap' in translated.read_text(encoding='utf-8')

def test_figures_tables_and_captions_never_enter_translation_requests(sample_pdf,tmp_path,mock_model,monkeypatch):
    def provider(self,service,prompt,payload,image=None):
        assert service != 'vision' or 'task' in payload
        for item in payload.get('items',[]) + payload.get('drafts',[]):
            assert not item['id'].startswith(('p1-b3','p1-b4','p1-b5'))
        return mock_model(self,service,prompt,payload,image)
    monkeypatch.setattr(Providers,'json',provider)
    root,job=run_fixture(sample_pdf,tmp_path,target_language='zh',translate_figures=True)
    with zipfile.ZipFile(root/'result.zip') as archive:
        assert 'TRANSLATION_STATUS.txt' not in archive.namelist()
        assert json.loads(archive.read('labels.json'))==[]


def test_comparison_map_handles_float_pages_and_legacy_jobs(tmp_path):
    from app.pdf_render import comparison_map
    path=tmp_path/'main.pagemap'
    path.write_text('p 1 1\np 2 1\np 2 3\np 1 2\np 0 1\nbad\n')
    assert comparison_map(path,3,3)==[[1,2],[1,3],None]
    path.write_text('1 1\n2 3\n')
    assert comparison_map(path,2,4)==[[1,2],[3,4]]


def test_cross_page_prose_and_references():
    from app.translate import join_page_continuations,prose_blocks
    doc=Document(pages=2,engine='test',blocks=[
        Block(id='a',page=1,text='This paragraph describes the observed distribution in the independent sample and ends in the middle of'),
        Block(id='b',page=2,text='a sentence that continues on this page without a new heading.'),
        Block(id='h',page=2,kind='heading',text='References'),
        Block(id='c',page=2,text='[1] Author. Original title.'),
        Block(id='d',page=2,kind='heading',text='Appendix'),
        Block(id='e',page=2,text='Additional results.')])
    join_page_continuations(doc)
    assert doc.blocks[0].end_page==2 and 'middle of a sentence' in doc.blocks[0].text
    assert [b.id for b in prose_blocks(doc)]==['a','h','d','e']
