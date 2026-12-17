import base64
import json
import time
import threading
from urllib.parse import urlsplit
from pathlib import Path
import httpx
from .config import Settings


class ProviderError(RuntimeError):
    def __init__(self, code, **params):
        self.code, self.params = code, params
        super().__init__(code)

    def message(self):
        return {'key': self.code, 'params': self.params}


def parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith('```'):
        text = '\n'.join(text.splitlines()[1:-1])
    try:
        value = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ProviderError('err.invalidJson') from exc
    if not isinstance(value, dict):
        raise ProviderError('err.invalidJson')
    return value


def image_content(path: Path) -> dict:
    encoded = base64.b64encode(path.read_bytes()).decode('ascii')
    return {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{encoded}'}}


class Providers:
    def __init__(self, cfg: Settings, cache_dir=None):
        self.cfg = cfg
        self.cache_dir=cache_dir
        self._client = None
        self._lock = threading.Lock()
        self.metrics = []

    def close(self):
        if self._client is not None:
            self._client.close()

    def client(self):
        with self._lock:
            if self._client is None:
                self._client = httpx.Client(timeout=self.cfg.model_timeout, follow_redirects=False)
            return self._client

    def chat(self, service: str, messages: list, *, structured=False) -> str:
        url = self.cfg.api_base_url.rstrip('/')
        key = self.cfg.api_key
        model = self.cfg.api_model
        if not url or not model:
            raise ProviderError('err.apiMissing')
        body = {'model': model, 'messages': messages, 'temperature': 0,
                'max_tokens': self.cfg.model_max_tokens}
        if structured and self.cfg.api_json_mode:
            body['response_format'] = {'type': 'json_object'}
        effort=self.cfg.reasoning_effort
        if urlsplit(url).hostname == 'api.deepseek.com':
            body['thinking']={'type':'disabled' if effort in {'auto','none'} else 'enabled'}
            if effort not in {'auto','none'}:
                body['reasoning_effort']=effort
        elif effort!='auto':
            body['reasoning_effort']=effort
        headers = {'Authorization': f'Bearer {key}'} if key else {}
        for attempt in range(3):
            started=time.monotonic()
            try:
                endpoint=url if url.endswith('/chat/completions') else f'{url}/chat/completions'
                response = self.client().post(endpoint, headers=headers, json=body)
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < 2:
                        delay = 2 ** attempt
                        if response.status_code == 429:
                            retry_after = response.headers.get('Retry-After', '').strip()
                            try:
                                delay = min(max(float(retry_after), 1.0), 60.0)
                            except ValueError:
                                pass
                        time.sleep(delay)
                        continue
                if response.is_error:
                    raise ProviderError('err.apiHttp', status=response.status_code)
                envelope=response.json()
                result = envelope['choices'][0]
                with self._lock:
                    self.metrics.append({'service':service,'seconds':round(time.monotonic()-started,3),
                        'finish_reason':result.get('finish_reason'),'usage':envelope.get('usage',{})})
                if result.get('finish_reason') == 'length':
                    raise ProviderError('err.truncated')
                text = result['message']['content']
                if not isinstance(text, str) or not text.strip():
                    raise ProviderError('err.emptyResponse')
                return text
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if attempt == 2:
                    raise ProviderError('err.apiConnection') from exc
                time.sleep(2 ** attempt)
            except (KeyError, IndexError, ValueError) as exc:
                raise ProviderError('err.apiSchema') from exc
        raise ProviderError('err.apiConnection')

    def json(self, service: str, system: str, payload: dict, image: Path | None = None) -> dict:
        text = json.dumps(payload, ensure_ascii=False)
        content = [image_content(image), {'type': 'text', 'text': text}] if image else text
        messages = [{'role':'system','content':system},{'role':'user','content':content}]
        for attempt in range(2):
            try:
                return parse_json(self.chat(service,messages,structured=True))
            except ProviderError as exc:
                if exc.code != 'err.invalidJson' or attempt:
                    raise
                messages[0]['content'] = system + ' Return one syntactically valid JSON object. Escape backslashes and control characters inside JSON strings. No Markdown fences.'

