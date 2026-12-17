"""Exercise the frozen Windows app against an explicitly simulated vision API.

No real provider is contacted and no real translation accuracy is inferred.
The child process receives a PATH without host Python or TeX installations.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
from app import __version__
from conftest import make_pdf

PAGE={'blocks':[
    {'kind':'heading','text':'Portable application validation','level':1},
    {'kind':'text','text':'We evaluate 24 samples. Performance improves by 12%.'},
    {'kind':'equation','text':r'E=mc^2'},
    {'kind':'table','cells':[['Method','Score'],['Baseline','76.3']]},
    {'kind':'figure','bbox':[80,485,920,725]}
],'issues':[]}
COUNTS={}


class API(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        messages=body['messages'];system=messages[0]['content']
        user=messages[-1]['content']
        if 'scientific document reconstruction' in system:
            assert isinstance(user,list) and user[0]['type']=='image_url'
            result=PAGE;name='page'
        elif 'scientific figure text localizer' in system:
            result={'labels':[{'source':'Baseline','target':'基线','bbox':[220,870,430,990]}],'issues':[]};name='figure'
        else:
            payload=json.loads(user[-1]["text"] if isinstance(user,list) else user)
            if 'drafts' in payload:
                result={'reviews':[{'id':item['id'],'text':item['translation'],'issues':[]} for item in payload['drafts']]};name='review'
            elif 'items' in payload:
                result={'translations':[{'id':item['id'],'text':'译文 '+item['text']} for item in payload['items']]};name='translation'
            else:
                result={'text':payload['translation'],'issues':[]};name='review'
        COUNTS[name]=COUNTS.get(name,0)+1
        data=json.dumps({'choices':[{'finish_reason':'stop','message':{'content':json.dumps(result,ensure_ascii=False)}}]}).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)


def main():
    root=ROOT/'build'/'portable-smoke'
    root.mkdir(parents=True,exist_ok=True)
    pointer=ROOT/'build/latest-windows-app.txt'
    app=Path(pointer.read_text(encoding='utf-8')) if pointer.exists() else ROOT/'build/release-staging/PaperWeave'
    executable=app/'PaperWeave.exe'
    fixture=make_pdf(root/'fixture.pdf')
    service=ThreadingHTTPServer(('127.0.0.1',0),API)
    threading.Thread(target=service.serve_forever,daemon=True).start()
    environment=os.environ.copy()
    environment.update(PORT='18765',DATA_DIR=str((root/'data').resolve()),API_BASE_URL=f'http://127.0.0.1:{service.server_port}/v1',API_KEY='simulated-test-only',API_MODEL='fixture-vision',PAPERWEAVE_NO_BROWSER='1')
    environment['PATH']=str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32')
    with (root/'application.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen([str(executable)],cwd=executable.parent,env=environment,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            base='http://127.0.0.1:18765'
            for _ in range(60):
                try:
                    configuration=httpx.get(base+'/api/config',timeout=1).json()
                    break
                except (httpx.HTTPError,ValueError):
                    if process.poll() is not None:
                        raise RuntimeError('Executable stopped; inspect build/portable-smoke/application.log')
                    time.sleep(.5)
            else:
                raise RuntimeError('Executable startup timed out')
            assert configuration['version']==__version__ and configuration['compiler_available'] and configuration['api_configured']
            response=httpx.post(base+'/api/jobs',files={'file':('fixture.pdf',fixture.read_bytes(),'application/pdf')},data={'options':json.dumps({'target_language':'zh'})},timeout=10)
            response.raise_for_status();job_id=response.json()['id']
            for _ in range(180):
                job=httpx.get(base+'/api/jobs/'+job_id).json()
                if job['status'] not in {'queued','running'}:
                    break
                time.sleep(.5)
            assert job['status']=='completed',job
            assert 'translation.pdf' in job['result']['files']
            assert all(COUNTS.get(name) for name in ['page','translation','review'])
            assert not COUNTS.get('figure')
            compare=httpx.get(base+'/api/jobs/'+job_id+'/comparison').json()
            assert compare['ranges'][0][0]==1
            result={'ok':True,'host_python_or_tex_on_path':False,'job':job_id,'status':job['status'],'api_calls':COUNTS}
            (root/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(json.dumps(result,ensure_ascii=True))
        finally:
            process.terminate();process.wait(timeout=15);service.shutdown()


if __name__=='__main__':
    main()
