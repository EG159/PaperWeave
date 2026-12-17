from pathlib import Path
import sys
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
ASSET_ROOT = Path(getattr(sys,'_MEIPASS',ROOT))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', extra='ignore', env_file_encoding='utf-8')
    host: str = '127.0.0.1'
    port: int = 8765
    data_dir: Path = ROOT / 'data'
    max_workers: int = Field(2, ge=1, le=8)
    max_pending_jobs: int = Field(12, ge=1, le=100)
    max_upload_mb: int = Field(50, ge=1, le=500)
    max_pages: int = Field(150, ge=1, le=1000)
    api_base_url: str = ''
    api_key: str = Field('', repr=False)
    api_model: str = ''
    api_json_mode: bool = True
    model_timeout: int = Field(180, ge=5, le=3600)
    model_max_tokens: int = Field(8192, ge=512, le=65536)
    page_concurrency: int = Field(2, ge=1, le=6)
    reasoning_effort: Literal['auto','none','low','high','max'] = 'auto'
    page_split_depth: int = Field(3, ge=1, le=4)
    latex_command: str = 'xelatex'
    compile_timeout: int = Field(180, ge=10, le=600)
    latex_font: str = ''
    ui_language: str = 'auto'

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir.resolve() / 'jobs'

    @property
    def api_configured(self) -> bool:
        return bool(self.api_base_url and self.api_model and self.api_key)


settings = Settings()
