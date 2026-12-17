import ctypes
import hashlib
import json
import locale
import os
import re
import threading
from pathlib import Path
from babel import Locale, UnknownLocaleError
from .config import ASSET_ROOT, Settings
from .preferences import save_preferences
from .prompts import INTERFACE
from .providers import Providers, ProviderError

EN = json.loads((ASSET_ROOT / 'static/locales/en.json').read_text(encoding='utf-8'))
ZH = json.loads((ASSET_ROOT / 'static/locales/zh-Hans.json').read_text(encoding='utf-8'))
CATALOG_HASH = hashlib.sha256(json.dumps(EN, sort_keys=True).encode()).hexdigest()[:16]
translation_lock = threading.Lock()


def normalize(value: str) -> str:
    value = value.strip().replace('_', '-').split('.')[0]
    if not re.fullmatch(r'[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}', value):
        raise ProviderError('err.locale')
    try:
        parsed = Locale.parse(value, sep='-')
        value = str(parsed).replace('_', '-')
    except (ValueError, UnknownLocaleError):
        value = value.lower()
    if value.lower() in {'zh', 'zh-cn', 'zh-sg', 'zh-hans', 'zh-hans-cn', 'zh-hans-sg'}:
        return 'zh-Hans'
    if value.lower() in {'zh-tw', 'zh-hk', 'zh-mo', 'zh-hant', 'zh-hant-tw', 'zh-hant-hk'}:
        return 'zh-Hant'
    return value


def system_language() -> str:
    candidates = []
    if os.name == 'nt':
        try:
            language_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            candidates.append(locale.windows_locale.get(language_id, ''))
        except (AttributeError, OSError):
            pass
    candidates.extend([os.environ.get('LC_ALL', ''), os.environ.get('LC_MESSAGES', ''), locale.getlocale()[0] or '', os.environ.get('LANG', '')])
    for candidate in candidates:
        try:
            return normalize(candidate)
        except ProviderError:
            continue
    return 'en'


def effective_language(requested: str) -> str:
    return system_language() if requested == 'auto' else normalize(requested)


def direction(code: str) -> str:
    try:
        return 'rtl' if Locale.parse(code, sep='-').character_order == 'right-to-left' else 'ltr'
    except (ValueError, UnknownLocaleError):
        return 'rtl' if code.split('-')[0] in {'ar', 'fa', 'he', 'ur', 'ps', 'dv', 'yi'} else 'ltr'


def built_in(code: str):
    if code.split('-')[0] == 'en':
        return EN
    if code == 'zh-Hans':
        return ZH
    return None


def cache_path(cfg: Settings, code: str) -> Path:
    return cfg.data_dir.resolve() / 'ui-translations' / f'{code}-{CATALOG_HASH}.json'


def valid_strings(strings, source=EN):
    if not isinstance(strings, dict) or set(strings) != set(source):
        return False
    for key, value in strings.items():
        if not isinstance(value, str) or not value.strip() or len(value) > 6000:
            return False
        if set(re.findall(r'\{\w+\}', source[key])) != set(re.findall(r'\{\w+\}', value)):
            return False
    return True


def read_cache(target):
    try:
        value=json.loads(target.read_text(encoding='utf-8'))
        return value if valid_strings(value) else None
    except (OSError,ValueError):
        return None


def get_bundle(cfg: Settings, requested='auto', *, generate=False, persist=False):
    code = effective_language(requested)
    strings, origin = built_in(code), 'builtin'
    target = cache_path(cfg, code)
    if strings is None and target.is_file():
        cached = read_cache(target)
        if cached is not None:
            strings, origin = cached, 'cache'
    if strings is None and generate:
        if not cfg.api_configured:
            raise ProviderError('err.apiMissing')
        with translation_lock:
            # A second request may have completed while this one waited.
            if target.is_file():
                cached = read_cache(target)
                if cached is not None:
                    strings, origin = cached, 'cache'
            if strings is None:
                result = {}
                items = list(EN.items())
                provider = Providers(cfg.model_copy(deep=True))
                try:
                    for index in range(0, len(items), 32):
                        batch = dict(items[index:index + 32])
                        output = provider.json('interface', INTERFACE, {'target_language': code, 'strings': batch}).get('strings')
                        if not valid_strings(output, batch):
                            raise ProviderError('err.uiTranslation')
                        result.update(output)
                finally:
                    provider.close()
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix('.tmp')
                temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
                temporary.replace(target)
                strings, origin = result, 'model'
    needs_translation = strings is None
    if strings is None:
        strings, origin = EN, 'fallback'
    if persist and not needs_translation:
        cfg.ui_language = requested if requested == 'auto' else code
        save_preferences(cfg)
    return {'locale': code if not needs_translation else 'en', 'requested_locale': code,
        'direction': direction(code) if not needs_translation else 'ltr', 'source': origin,
        'needs_translation': needs_translation, 'strings': strings}
