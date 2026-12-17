"""Local-only preferences. Secret values are never returned by the HTTP API."""
import json
import os
import threading
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, model_validator
from .config import Settings

preference_lock=threading.Lock()


class APISettings(BaseModel):
    base_url: str = Field(max_length=2048)
    model: str = Field(max_length=200)
    key: str = Field('', max_length=4096, repr=False)
    json_mode: bool = True
    reasoning_effort: Literal['auto','none','low','high','max'] = 'auto'
    max_tokens: int = Field(8192,ge=512,le=65536)
    concurrency: int = Field(2,ge=1,le=6)

    @model_validator(mode='after')
    def validate_url(self):
        parsed = urlsplit(self.base_url.strip())
        if parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('err.settingsUrl')
        if not self.model.strip():
            raise ValueError('err.apiMissing')
        if any(ord(character)<32 for character in self.key+self.model):
            raise ValueError('err.apiMissing')
        self.base_url = self.base_url.strip().rstrip('/')
        self.model = self.model.strip()
        return self


def path(cfg: Settings):
    return cfg.data_dir.resolve() / 'preferences.json'


def load_preferences(cfg: Settings):
    target = path(cfg)
    if target.is_file():
        value = json.loads(target.read_text(encoding='utf-8'))
        for key in ['api_base_url', 'api_key', 'api_model', 'api_json_mode', 'ui_language','reasoning_effort','model_max_tokens','page_concurrency']:
            if key in value:
                setattr(cfg, key, value[key])


def save_preferences(cfg: Settings):
    with preference_lock:
        _save_preferences(cfg)


def _save_preferences(cfg: Settings):
    target = path(cfg)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix('.tmp')
    value = {key: getattr(cfg, key) for key in ['api_base_url', 'api_key', 'api_model', 'api_json_mode', 'ui_language','reasoning_effort','model_max_tokens','page_concurrency']}
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    if os.name != 'nt':
        temporary.chmod(0o600)
    temporary.replace(target)
