import uvicorn
import os
import threading
import time
import urllib.request
import webbrowser
from app.config import settings


def main():
    if settings.host not in {'127.0.0.1', 'localhost', '::1'}:
        raise SystemExit('Set HOST=127.0.0.1. PaperWeave is a local application.')
    url=f'http://{settings.host}:{settings.port}'
    print('PaperWeave:',url,flush=True)
    if os.environ.get('PAPERWEAVE_NO_BROWSER')!='1':
        def open_browser():
            for _ in range(30):
                try:
                    with urllib.request.urlopen(url+'/api/config',timeout=1):
                        webbrowser.open(url)
                    return
                except OSError:
                    time.sleep(.5)
        threading.Thread(target=open_browser,daemon=True).start()
    uvicorn.run('app.main:app', host=settings.host, port=settings.port)


if __name__ == '__main__':
    main()
