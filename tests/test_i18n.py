import json
import re
import pytest
from app.config import ROOT,Settings
from app.providers import Providers,ProviderError
from app import i18n


def test_bundled_catalogues_and_all_markup_keys_match():
    assert i18n.valid_strings(i18n.ZH)
    html=(ROOT/'static/index.html').read_text(encoding='utf-8')
    keys=re.findall(r'data-i18n(?:-placeholder|-aria-label|-title|-alt)?="([^"]+)"',html)
    assert all(key in i18n.EN for key in keys)


def test_auto_uses_os_language_and_rtl_is_correct(monkeypatch):
    monkeypatch.setattr(i18n,'system_language',lambda:'zh-Hans')
    cfg=Settings(_env_file=None)
    assert i18n.get_bundle(cfg,'auto')['locale']=='zh-Hans'
    assert i18n.direction('ar')=='rtl' and i18n.direction('ja')=='ltr'
    assert i18n.normalize('zh_TW')=='zh-Hant'
    with pytest.raises(ProviderError):
        i18n.normalize('../../data')


def test_model_generated_language_is_cached_and_placeholders_preserved(tmp_path,monkeypatch):
    cfg=Settings(_env_file=None,data_dir=tmp_path,api_base_url='https://model.example/v1',api_key='secret',api_model='vision')
    calls=[]
    def translate(self,service,system,payload,image=None):
        calls.append(payload)
        return {'strings':{key:'FR '+value for key,value in payload['strings'].items()}}
    monkeypatch.setattr(Providers,'json',translate)
    result=i18n.get_bundle(cfg,'fr',generate=True,persist=True)
    assert result['locale']=='fr' and result['source']=='model'
    assert result['strings']['import.limits'].count('{size}')==1
    count=len(calls)
    assert i18n.get_bundle(cfg,'fr',generate=True)['source']=='cache' and len(calls)==count
    assert cfg.ui_language=='fr'
    assert 'secret' not in i18n.cache_path(cfg,'fr').read_text(encoding='utf-8')


def test_invalid_ui_translation_never_applies_or_writes_partial_cache(tmp_path,monkeypatch):
    cfg=Settings(_env_file=None,data_dir=tmp_path,api_base_url='https://model.example/v1',api_key='secret',api_model='vision')
    monkeypatch.setattr(Providers,'json',lambda *a,**kw:{'strings':{'bad':'incomplete'}})
    with pytest.raises(ProviderError,match='err.uiTranslation'):
        i18n.get_bundle(cfg,'de',generate=True,persist=True)
    assert cfg.ui_language=='auto' and not i18n.cache_path(cfg,'de').exists()


def test_unconfigured_rare_language_has_explicit_fallback():
    cfg=Settings(_env_file=None)
    result=i18n.get_bundle(cfg,'sw')
    assert result['needs_translation'] and result['source']=='fallback'


def test_corrupt_cached_interface_does_not_prevent_startup(tmp_path):
    cfg=Settings(_env_file=None,data_dir=tmp_path)
    path=i18n.cache_path(cfg,'fr');path.parent.mkdir(parents=True);path.write_text('{incomplete',encoding='utf-8')
    result=i18n.get_bundle(cfg,'fr')
    assert result['needs_translation'] and result['locale']=='en'
