import json
import shutil
import zipfile
from pathlib import Path
import logging
from .config import Settings
from .models import JobOptions
from .store import Store
from .providers import Providers, ProviderError
from .extract import extract
from .translate import translate_document
from .artwork import prepare_artwork
from .latex import write_project, compile_project
from .pipeline_utils import dump


class Cancelled(Exception):
    pass


def run_job(job_id: str, cfg: Settings, store: Store):
    job = store.get(job_id)
    options = JobOptions.model_validate(job['options'])
    root = cfg.jobs_dir / job_id
    output = root / 'output'
    output.mkdir(exist_ok=True)
    provider = Providers(cfg,cache_dir=root/'checkpoints'/'text')
    report = {'human_verified': False, 'accuracy_guarantee': False, 'warnings': [], 'compilation': {},
              'translation_audit': [], 'figure_audit': [], 'source_filename': job['filename']}

    def cancel():
        if store.get(job_id)['status'] == 'cancel_requested':
            raise Cancelled()

    def progress(value, stage, **params):
        cancel()
        store.update(job_id, progress=value, stage=json.dumps({'key':stage,'params':params}))

    try:
        cancel()
        if not store.start(job_id):
            cancel()
            return
        shutil.copy2(root / 'original.pdf', output / 'original.pdf')
        source_dir = output / 'source'
        source_dir.mkdir(exist_ok=True)
        engine = 'vision-api'
        document = extract(root / 'original.pdf', source_dir, provider, progress, cancel,cache_dir=root/'checkpoints'/'pages')
        dump(output / 'document.json', document.model_dump())
        report['engine'] = engine
        report['reasoning_effort']=cfg.reasoning_effort
        report['pages'] = document.pages
        progress(46, 'stage.source')
        write_project(document, source_dir, cfg)
        report['compilation']['source'] = compile_project(source_dir, cfg)
        report['warnings'].extend(document.warnings)
        translation_error = None
        if options.target_language.strip():
            target = options.target_language.strip()
            report['target_language'] = target
            translated_dir = output / 'translated'
            translated_dir.mkdir(exist_ok=True)
            try:
                body, artwork = prepare_artwork(document, root/'original.pdf', translated_dir)
                report['artwork'] = artwork
                report['layout'] = {'mode':'reflow'}
                for entry in artwork:
                    if entry['full_page_fallback']:
                        report['warnings'].append(json.dumps({'key':'artwork.fullPage','params':{'page':entry['page']}}))
                translated = translate_document(body, target, options.glossary, provider,
                    progress, cancel, report['translation_audit'],source_dir/'pages')
                incomplete = sum(item['review'] in {'source_retained','draft_only'}
                                 for item in report['translation_audit'])
                if incomplete:
                    translation_error = 'err.translationIncomplete'
                    report['translation_error'] = translation_error
                    report['warnings'].insert(0,json.dumps({'key':translation_error,'params':{'count':incomplete}}))
                write_project(translated, translated_dir, cfg, target)
                dump(output / 'translated-document.json', translated.model_dump())
                progress(88, 'stage.compiling')
                report['compilation']['translated'] = compile_project(translated_dir, cfg)
                report['warnings'].extend(translated.warnings)
                if not report['compilation']['translated']['ok']:
                    translation_error = 'err.translationCompilation'
                    report['translation_error'] = translation_error
                    report['warnings'].insert(0,translation_error)
                if report['compilation']['translated']['ok']:
                    shutil.copy2(translated_dir/'main.pdf',output/'complete-translation.pdf')
                    shutil.copy2(translated_dir/'main.pdf', output/'translation.pdf')
            except Cancelled:
                raise
            except Exception as exc:
                translation_error = str(exc)
                report['warnings'].insert(0,'Translation did not complete: ' + translation_error)
                report['translation_error'] = translation_error
        cancel()
        issues = sum(len(item['issues']) for item in report['translation_audit'])
        issues += sum(len(item['issues']) for item in report['figure_audit'])
        report['review_issue_count'] = issues
        report['api_requests']=provider.metrics
        for name, compilation in report['compilation'].items():
            if not compilation['ok']:
                report['warnings'].append(f'{name} PDF not generated: ' + compilation['reason'])
            if compilation.get('missing_glyphs'):
                report['warnings'].append(f'{name}: missing font glyphs; install fonts for the target script and recompile.')
            if compilation.get('overflow_warnings'):
                report['warnings'].append(f'{name}: {compilation["overflow_warnings"]} layout overflow warnings. Check the PDF.')
        report['warnings'] = list(dict.fromkeys(report['warnings']))
        dump(output / 'report.json', report)
        dump(output / 'labels.json', report['figure_audit'])
        if translation_error:
            (output/'TRANSLATION_STATUS.txt').write_text('Translation incomplete: '+translation_error+'\nSee report.json for details.',encoding='utf-8')
        else:
            (output/'TRANSLATION_STATUS.txt').unlink(missing_ok=True)
        (output / 'README.md').write_text(project_readme(report), encoding='utf-8')
        progress(96, 'stage.packaging')
        archive = root / 'result.zip'
        temporary_archive = root / 'result.pending.zip'
        with zipfile.ZipFile(temporary_archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
            for path in output.rglob('*'):
                if path.is_file() and path.suffix not in {'.aux', '.out', '.toc', '.log'}:
                    bundle.write(path, path.relative_to(output).as_posix())
                elif path.name == 'compile.log':
                    bundle.write(path, path.relative_to(output).as_posix())
        cancel()
        temporary_archive.replace(archive)
        complete_pdf = report['compilation']['source']['ok'] and not report['compilation']['source'].get('missing_glyphs')
        if options.target_language:
            translated_compile = report['compilation'].get('translated', {})
            complete_pdf = complete_pdf and translated_compile.get('ok', False) and not translated_compile.get('missing_glyphs') and not translation_error
        result = {'pages': document.pages, 'engine': engine, 'warnings': report['warnings'],
            'review_issue_count': issues, 'human_verified': False,
            'files': ['result.zip', 'original.pdf', 'report.json', 'document.json', 'README.md'],
            'layout_mode':'reflow', 'compilation': report['compilation'], 'translation_error':translation_error}
        if (source_dir / 'main.pdf').exists():
            result['files'].append('source.pdf')
        if (output / 'translated/main.pdf').exists():
            result['files'].append('complete.pdf')
        if (output / 'translation.pdf').exists():
            result['files'].append('translation.pdf')
        if not store.finish(job_id, 'completed' if complete_pdf else 'partial',
            'stage.done' if complete_pdf else 'stage.partial', result):
            cancel()
    except Cancelled:
        store.update(job_id, status='cancelled', stage='stage.cancelled')
    except Exception as exc:
        logging.exception('Paper task failed: %s', job_id)
        error=exc.message() if isinstance(exc,ProviderError) else {'key':'err.unexpected','params':{}}
        store.update(job_id, status='failed', error=json.dumps(error), stage='stage.failed')
    finally:
        dump(root/'request-metrics.json',{'requests':provider.metrics,'reasoning_effort':cfg.reasoning_effort})
        provider.close()


def project_readme(report):
    warnings = '\n'.join('- ' + message for message in report['warnings']) or '- No automated warnings; manual verification is still required.'
    return f'''# PaperWeave Reconstructed LaTeX Project

## Files
- `original.pdf`: The uploaded original paper, unchanged.
- `source/main.tex`: Reconstructed source LaTeX; `source/main.pdf` is included when compilation succeeds.
- `translated/main.tex` and `translation.pdf`: Generated when translation is enabled and succeeds.
- `translated/main.pdf` and `complete-translation.pdf`: Continuous-reflow translated PDF (identical content to `translation.pdf`).
- `source/assets/` and `translated/assets/`: Extracted source figures and original artwork crops used in the translation.
- `document.json` / `translated-document.json`: Structured blocks keyed by original page number.
- `report.json`: Segment-by-segment source/target audit, model review issues, artwork crop coordinates, and build status.
- `source/pages/`: Per-page rendered images and raw vision-model responses.

## Compiling
Run `xelatex -no-shell-escape main.tex` twice inside `source/` or `translated/`.
On Overleaf, upload the contents of `source/` or `translated/` as the project root and set the compiler to **XeLaTeX**.
CJK documents require CJK fonts; other scripts may require Noto fonts and adjusting the font setup in `main.tex`.
Arabic, Persian, Urdu, and Hebrew enable RTL layout, though formulas and mixed-direction text still need manual inspection.

## Image paths
LaTeX references images via relative paths under `assets/`. Missing coordinates generate compile-safe placeholders (`assets/replace-<block-id>.png`) so compilation does not abort; replace the placeholder file and recompile as needed.

## Scope and quality
- Engine: {report.get('engine')} | Original pages: {report.get('pages')}
- This is an editable semantic reconstruction, not a recovery of the author's original TeX or a pixel-identical journal template.
- Automated model review is not an independent human expert check. Verify equations, numbers, tables, citations, negation, and terminology against `original.pdf`.

## Notices from this run
{warnings}
'''
