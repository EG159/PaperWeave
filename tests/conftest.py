from io import BytesIO
import sys
from pathlib import Path
import fitz
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def make_pdf(destination: Path):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((48, 60), 'Reconstructing Scientific Documents', fontsize=19)
    page.insert_text((48, 87), 'A reproducible document conversion fixture', fontsize=11)
    page.insert_text((48, 128), '1. Introduction', fontsize=15)
    page.insert_textbox(fitz.Rect(48, 147, 547, 235),
        'We evaluate 24 samples with a learning rate of 0.01. '
        'The result improves by 12%. Figures and tables must retain their meaning.\n'
        'This document is generated test data, not a published research paper.', fontsize=11)
    page.insert_text((48, 260), '2. Results', fontsize=15)
    for x in [48, 260, 547]:
        page.draw_line((x, 280), (x, 370), color=(.3, .3, .3))
    for y in [280, 310, 340, 370]:
        page.draw_line((48, y), (547, y), color=(.3, .3, .3))
    for x, y, text in [(58,300,'Method'),(270,300,'Score'),(58,330,'Baseline'),(270,330,'76.3'),(58,360,'Proposed'),(270,360,'82.0')]:
        page.insert_text((x,y),text,fontsize=11)
    image = Image.new('RGB', (800, 320), 'white')
    draw = ImageDraw.Draw(image)
    draw.line([(80,30),(80,270),(740,270)],fill='#606060',width=3)
    draw.rectangle((180,155,310,268),fill='#91a57e')
    draw.rectangle((460,75,590,268),fill='#ba644c')
    draw.text((182,285),'Baseline',fill='black',font_size=20)
    draw.text((460,285),'Proposed',fill='black',font_size=20)
    draw.text((20,30),'Score',fill='black',font_size=20)
    buffer = BytesIO(); image.save(buffer,format='PNG')
    page.insert_image(fitz.Rect(48,410,547,610),stream=buffer.getvalue())
    page.insert_text((48,640),'Figure 1. Performance comparison on 24 samples.',fontsize=10)
    page.insert_text((48,694),'3. Conclusion',fontsize=15)
    page.insert_text((48,719),'The exported project should compile without external image files.',fontsize=11)
    document.save(destination)
    document.close()
    return destination


@pytest.fixture
def sample_pdf(tmp_path):
    return make_pdf(tmp_path / 'fixture.pdf')


@pytest.fixture
def page_response():
    return {'blocks':[
        {'kind':'heading','text':'Reconstructing Scientific Documents','bbox':[80,40,930,90],'level':1},
        {'kind':'text','text':'We evaluate 24 samples with a learning rate of 0.01. The result improves by 12%.','bbox':[80,170,920,260]},
        {'kind':'equation','text':r'E=mc^2','bbox':[80,270,500,300]},
        {'kind':'table','cells':[['Method','Score'],['Baseline','76.3'],['Proposed','82.0']],'bbox':[80,330,920,440]},
        {'kind':'figure','text':'','bbox':[80,485,920,725]},
        {'kind':'text','text':'Figure 1. Performance comparison on 24 samples.','bbox':[80,745,920,780]}
    ],'issues':[]}


@pytest.fixture
def mock_model(monkeypatch,page_response):
    from app.providers import Providers
    def respond(self,service,system,payload,image=None):
        if 'task' in payload:
            assert image and image.is_file()
            return page_response
        if service=='vision':
            return {'labels':[{'source':'Baseline','target':'基线','bbox':[220,870,430,990]}],'issues':[]}
        if 'drafts' in payload:
            return {'reviews':[{'id':item['id'],'text':item['translation'],'issues':[]} for item in payload['drafts']]}
        if 'items' in payload:
            return {'translations':[{'id':item['id'],'text':'基线' if item['text']=='Baseline' else '译文 '+item['text']} for item in payload['items']]}
        return {'text':payload['translation'],'issues':[]}
    monkeypatch.setattr(Providers,'json',respond)
    return respond
