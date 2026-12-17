import re
import shutil
import subprocess
from pathlib import Path
from .config import Settings
from .models import Document
from .tex_runtime import compiler_path, compiler_environment

ESCAPES = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$',
           '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}',
           '⊙': r'\ensuremath{\odot}', '∈': r'\ensuremath{\in}', '▷': r'\ensuremath{\triangleright}'}


def escape(text: str) -> str:
    return ''.join(ESCAPES.get(c, c) for c in text.replace('\x00', '').replace('\ufffd', '?'))


MATH_COMMANDS = set(('frac dfrac tfrac sqrt sum prod int iint iiint oint lim limsup liminf '
    'sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln exp det dim ker max min sup inf '
    'alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega '
    'Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega '
    'mathbf mathrm mathit mathsf mathtt mathcal mathbb boldsymbol text operatorname '
    'left right big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr '
    'overline underline vec hat widehat tilde widetilde bar dot ddot dots cdots ldots vdots ddots '
    'times cdot div pm mp le leq ge geq ne neq approx sim simeq equiv propto in notin ni subset supset subseteq supseteq '
    'cup cap setminus emptyset varnothing forall exists nexists neg land lor wedge vee '
    'to rightarrow leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow mapsto implies iff '
    'infty partial nabla ell hbar Re Im top bot perp parallel angle triangle '
    'langle rangle lvert rvert lVert rVert vert Vert mid colon quad qquad thinspace space '
    'underbrace overbrace underset overset stackrel binom dbinom tbinom bmod mod pmod '
    'begin end tag nonumber notag displaystyle textstyle scriptstyle limits nolimits '
    'color boxed phantom hphantom vphantom substack '\
    'prime dagger ddagger ast star circ bullet check breve acute grave mathop mathrel mathbin '
    'mathord mathopen mathclose mathpunct').split())
MATH_ENVS = {'matrix', 'pmatrix', 'bmatrix', 'Bmatrix', 'vmatrix', 'Vmatrix', 'smallmatrix', 'cases', 'aligned', 'gathered', 'split', 'array'}


def safe_math(value: str) -> bool:
    if '^^' in value or any(ord(char) < 32 and char not in '\n\r\t' for char in value):
        return False
    commands = re.findall(r'\\([A-Za-z]+)', value)
    if any(command not in MATH_COMMANDS for command in commands):
        return False
    if any(env not in MATH_ENVS for env in re.findall(r'\\(?:begin|end)\{([^}]+)\}', value)):
        return False
    depth = 0
    for char in re.sub(r'\\[{}]', '', value):
        if char == '{':
            depth += 1
        if char == '}':
            depth -= 1
        if depth < 0:
            return False
    return depth == 0 and '$' not in value and '%' not in value and '#' not in value


def inline(text: str, warnings: list[str]) -> str:
    pieces = re.split(r'(\$[^$\n]+\$|\\\(.*?\\\))', text)
    rendered = []
    for piece in pieces:
        if piece.startswith('$') and piece.endswith('$'):
            math = piece[1:-1]
        elif piece.startswith(r'\(') and piece.endswith(r'\)'):
            math = piece[2:-2]
        else:
            # Preserve words across PDF line breaks, without guessing hyphenation.
            clean = escape(piece).replace('\r', ' ').replace('\n', ' ')
            clean = re.sub(r'https?://[a-zA-Z0-9./:-]+',
                           lambda m: re.sub(r'([./-])', r'\1\\allowbreak{}', m[0]), clean)
            clean = re.sub(r'\*\*(.+?)\*\*', lambda m: r'\textbf{' + m[1] + '}', clean)
            rendered.append(clean)
            continue
        if safe_math(math):
            rendered.append('$' + math + '$')
        else:
            warnings.append('An inline formula contains an unsupported LaTeX command and was kept as plain text; please verify.')
            rendered.append(escape(piece))
    return ''.join(rendered)


def infer_language(text: str) -> str:
    scripts = {'ar': (0x600, 0x6ff), 'he': (0x590, 0x5ff), 'hi': (0x900, 0x97f),
        'bn': (0x980, 0x9ff), 'ta': (0xb80, 0xbff), 'te': (0xc00, 0xc7f),
        'kn': (0xc80, 0xcff), 'ml': (0xd00, 0xd7f), 'gu': (0xa80, 0xaff),
        'pa': (0xa00, 0xa7f), 'th': (0xe00, 0xe7f), 'lo': (0xe80, 0xeff),
        'km': (0x1780, 0x17ff), 'my': (0x1000, 0x109f), 'si': (0xd80, 0xdff),
        'am': (0x1200, 0x137f), 'bo': (0xf00, 0xfff), 'ka': (0x10a0, 0x10ff),
        'hy': (0x530, 0x58f), 'ko': (0xac00, 0xd7af), 'ja': (0x3040, 0x30ff)}
    counts = {language: sum(start <= ord(char) <= end for char in text) for language, (start, end) in scripts.items()}
    language = max(counts, key=counts.get)
    return language if counts[language] >= 5 else 'en'


def font_setup(language: str, cfg: Settings, text: str) -> str:
    if language == 'auto':
        language = infer_language(text)
    lang = language.lower().split('-')[0].split('_')[0]
    candidates = ['Libertinus Serif', 'TeX Gyre Termes', 'Times New Roman', 'DejaVu Serif']
    scripts = {
        'ar': ['Noto Naskh Arabic', 'Amiri', 'Times New Roman'],
        'fa': ['Noto Naskh Arabic', 'Amiri', 'Times New Roman'],
        'ur': ['Noto Nastaliq Urdu', 'Noto Naskh Arabic', 'Times New Roman'],
        'he': ['Noto Serif Hebrew', 'David', 'Arial'],
        'hi': ['Noto Serif Devanagari', 'Nirmala UI'], 'mr': ['Noto Serif Devanagari', 'Nirmala UI'],
        'ne': ['Noto Serif Devanagari', 'Nirmala UI'], 'bn': ['Noto Serif Bengali', 'Nirmala UI'],
        'ta': ['Noto Serif Tamil', 'Nirmala UI'], 'te': ['Noto Serif Telugu', 'Nirmala UI'],
        'kn': ['Noto Serif Kannada', 'Nirmala UI'], 'ml': ['Noto Serif Malayalam', 'Nirmala UI'],
        'gu': ['Noto Serif Gujarati', 'Nirmala UI'], 'pa': ['Noto Serif Gurmukhi', 'Nirmala UI'],
        'th': ['Noto Serif Thai', 'Leelawadee UI'], 'lo': ['Noto Serif Lao', 'Leelawadee UI'],
        'km': ['Noto Serif Khmer', 'Leelawadee UI'], 'my': ['Noto Serif Myanmar', 'Myanmar Text'],
        'si': ['Noto Serif Sinhala', 'Nirmala UI'], 'am': ['Noto Serif Ethiopic', 'Nyala'],
        'bo': ['Noto Serif Tibetan', 'Microsoft Himalaya'], 'ka': ['Noto Serif Georgian', 'Sylfaen'],
        'hy': ['Noto Serif Armenian', 'Sylfaen'],
    }
    candidates = ([cfg.latex_font] if cfg.latex_font else []) + scripts.get(lang, []) + candidates
    # Font names are configuration, but still constrain TeX metacharacters.
    candidates = [re.sub(r'[^\w .-]', '', candidate) for candidate in candidates]
    setup = r'\setmainfont{TeX Gyre Termes}'
    for candidate in reversed(candidates):
        setup = r'\IfFontExistsTF{' + candidate + r'}{\setmainfont{' + candidate + '}}{' + setup + '}'
    if re.search(r'[\u3000-\u9fff\uac00-\ud7af]', text) or lang in {'zh', 'ja', 'ko'}:
        fonts = ['Noto Serif CJK SC', 'SimSun', 'FandolSong-Regular']
        if lang == 'ja':
            fonts = ['Noto Serif CJK JP', 'Yu Mincho', 'MS Mincho'] + fonts
        if lang == 'ko':
            fonts = ['Noto Serif CJK KR', 'Malgun Gothic'] + fonts
        cjk = r'\setCJKmainfont{FandolSong-Regular}'
        for font in reversed(fonts):
            cjk = r'\IfFontExistsTF{' + font + r'}{\setCJKmainfont{' + font + '}}{' + cjk + '}'
        setup += '\n' + r'\usepackage{xeCJK}' + '\n' + cjk
    if lang in {'ar', 'fa', 'ur', 'he'}:
        names = {'ar': 'arabic', 'fa': 'farsi', 'ur': 'urdu', 'he': 'hebrew'}
        setup += '\n' + r'\usepackage{polyglossia}\setdefaultlanguage{' + names[lang] + '}'
        # polyglossia needs a script-specific font alias.
        command = '\\newfontfamily\\' + names[lang] + r'font[Script=' + ('Hebrew' if lang == 'he' else 'Arabic') + ']'
        alias = command + '{Times New Roman}'
        for candidate in reversed(candidates):
            alias = r'\IfFontExistsTF{' + candidate + '}{' + command + '{' + candidate + '}}{' + alias + '}'
        setup += '\n' + alias
    return setup


PAGE_NUMBER = re.compile(r'\s*(?:page\s*)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?\s*', re.I)
ROMAN = re.compile(r'c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})')


def is_page_number(block, document) -> bool:
    """A bare page number in the top or bottom margin is not document content.

    It is kept in document.json but omitted from the typeset body, where the
    rebuilt PDF supplies its own numbering.
    """
    if block.kind != 'text' or not block.bbox or not document.page_size:
        return False
    text = block.text.strip()
    if not text or len(text) > 24:
        return False
    roman = len(text) <= 7 and (text.islower() or text.isupper()) and bool(ROMAN.fullmatch(text.lower()))
    if not (PAGE_NUMBER.fullmatch(text) or roman):
        return False
    height = document.page_size[1]
    return block.bbox[1] > .92 * height or block.bbox[3] < .05 * height


def figure_width(block, document) -> str:
    """Keep a figure's share of the original page instead of expanding everything to full width."""
    if block.bbox and document.page_size:
        page = document.page_size[0]
        if page:
            share = (block.bbox[2] - block.bbox[0]) / (.84 * page)
            return f'{min(1.0, max(.18, share)):.2f}'
    return '.95'


def paragraphs(text: str, warnings: list[str]) -> list[str]:
    """Split a block into paragraphs without merging separate prose paragraphs.

    Extraction models return one block per paragraph, but some return a whole
    page with blank lines between paragraphs.  A blank line must become a new
    LaTeX paragraph; a single line break is only a wrap and becomes a space.
    """
    chunks = re.split(r'\n[ \t]*\n+',
                      text.replace('\r\n', '\n').replace('\r', '\n').strip())
    return [inline(chunk, warnings) for chunk in chunks if chunk.strip()]


def column_weights(rows: list[list[str]], indices: list[int]) -> list[float]:
    """Give wider columns to genuinely wider content instead of equal thirds."""
    averages = []
    for index in indices:
        cells = [row[index] for row in rows if index < len(row) and row[index].strip()]
        lengths = sorted(len(cell) for cell in cells)
        median = lengths[len(lengths) // 2] if lengths else 1
        averages.append(max(4, median) ** .6)
    total = sum(averages) or 1.0
    weights = [min(.7, max(.08, value / total)) for value in averages]
    total = sum(weights)
    return [value / total for value in weights]


def write_project(document: Document, directory: Path, cfg: Settings, language='auto') -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    warnings = document.warnings
    content = []
    skipped_numbers = 0
    for index, block in enumerate(document.blocks):
        last_on_page = index + 1 == len(document.blocks) or document.blocks[index+1].page != block.page
        if is_page_number(block, document) or (last_on_page and block.kind == 'text'
                and block.text.strip() == str(block.page) and block.bbox and document.page_size
                and block.bbox[1] > .72 * document.page_size[1]):
            skipped_numbers += 1
            continue
        mark = r'\pwmark{' + str(block.page) + '}' if language != 'auto' else ''
        if mark and block.end_page and block.end_page != block.page:
            mark += r'\pwmark{' + str(block.end_page) + '}'
        content.append(f'% source block: {block.id}, original page {block.page}')
        if block.kind == 'heading':
            command = ['section', 'subsection', 'subsubsection'][min(max(block.level, 1), 3) - 1]
            content.append('\\' + command + '*{' + inline(block.text, warnings) + mark + '}')
        elif block.kind == 'equation':
            if safe_math(block.text):
                content.append(r'\[' + block.text + (r'\hbox{' + mark + '}' if mark else '') + r'\]')
            else:
                warnings.append(f'{block.id}: Equation contains an unsupported LaTeX command and was kept as plain text; please verify.')
                content.append(escape(block.text) + mark)
        elif mark and block.kind in {'figure', 'table'} and block.asset:
            path = block.asset
            if not re.fullmatch(r'assets/[\w.-]+\.(png|pdf|jpg)', path):
                raise ValueError('Invalid image asset path')
            environment = block.kind
            content.append(r'\begin{' + environment + r'}[!htbp]\centering')
            content.append(r'\includegraphics[width=\linewidth,height=.82\textheight,keepaspectratio]{' + path + '}' + mark)
            if block.text:
                content.append(r'\par\small ' + inline(block.text, warnings))
            content.append(r'\end{' + environment + '}')
        elif block.kind == 'table' and block.cells:
            total = max(len(row) for row in block.cells)
            for start in range(0, total, 8):
                # Repeat the row identifier on each continuation of a wide table.
                indices = ([0] if start else []) + list(range(start, min(start + 8, total)))
                weights = column_weights(block.cells, indices)
                # e-TeX accepts a decimal coefficient before a dimension, not after "*".
                spec = ''.join(
                    r'>{\raggedright\arraybackslash}p{\dimexpr ' + f'{weight:.4f}' +
                    r'\linewidth-2\tabcolsep\relax}' for weight in weights)
                content.append(r'{\small\begin{longtable}{' + spec + r'}\hline')
                for row in block.cells:
                    values = (inline(row[i], warnings) if i < len(row) else '' for i in indices)
                    content.append(' & '.join(values) + r' \\ \hline')
                content.append(r'\end{longtable}}')
        elif block.kind == 'figure':
            path = block.asset or f'assets/replace-{block.id}.png'
            # Asset paths only come from our extraction/translation code.
            if not re.fullmatch(r'assets/[\w.-]+\.(png|pdf|jpg)', path):
                raise ValueError('Invalid image asset path')
            content.append(r'\begin{center}\IfFileExists{' + path +
                           r'}{\includegraphics[width=' + figure_width(block, document) +
                           r'\linewidth,height=.72\textheight,keepaspectratio]{' + path +
                           r'}}{\fbox{\parbox{.85\linewidth}{\centering Image placeholder: \texttt{' +
                           escape(path) + r'}}}}\end{center}')
            if block.text:
                content.extend(inline(line, warnings) for line in block.text.splitlines() if line.strip())
        else:
            parts = paragraphs(block.text, warnings)
            if mark and parts:
                parts[0] = r'\leavevmode' + mark + ' ' + parts[0]
                parts[-1] += mark
            content.extend(parts)
    all_text = '\n'.join(b.text + str(b.cells or '') for b in document.blocks)
    if skipped_numbers:
        warnings.append(f'{skipped_numbers} margin page number(s) were omitted from the typeset body; '
                        'the rebuilt PDF numbers its own pages.')
    # Delayed writes follow the text or float to the physical page where TeX ships it.
    mapping = ''
    if language != 'auto':
        mapping = ('\\newwrite\\pagemap\n\\immediate\\openout\\pagemap=main.pagemap\n'
                   + r'''\newcommand{\pwmark}[1]{\write\pagemap{p #1 \thepage}}
\renewcommand{\topfraction}{.92}
\renewcommand{\bottomfraction}{.85}
\renewcommand{\textfraction}{.08}
\renewcommand{\floatpagefraction}{.78}
''')
    tex = r'''% Compile with XeLaTeX. Generated reconstruction; compare with original.pdf.
\documentclass[11pt,a4paper]{article}
\usepackage[margin=24mm]{geometry}
\usepackage{fontspec}
''' + font_setup(language, cfg, all_text) + r'''
\usepackage{amsmath,amssymb,graphicx,longtable,array,xcolor}
\usepackage[unicode,hidelinks]{hyperref}
\setlength{\emergencystretch}{4em}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt}
\raggedbottom
''' + mapping + r'''\begin{document}
''' + '\n\n'.join(content) + '\n' + r'\end{document}' + '\n'
    path = directory / 'main.tex'
    path.write_text(tex, encoding='utf-8')
    (directory / 'latexmkrc').write_text("$pdf_mode = 5;\n$xelatex = 'xelatex -no-shell-escape -interaction=nonstopmode %O %S';\n", encoding='utf-8')
    return path


def compile_project(directory: Path, cfg: Settings) -> dict:
    executable = compiler_path(cfg.latex_command)
    if not executable:
        return {'ok': False, 'reason': 'XeLaTeX was not found. Install TeX Live or MiKTeX (or run the startup script) and try again.'}
    stdout = []
    try:
        for _ in range(2):
            result = subprocess.run([executable, '-no-shell-escape', '-interaction=nonstopmode',
                '-halt-on-error', '-file-line-error', 'main.tex'], cwd=directory,
                capture_output=True, timeout=cfg.compile_timeout, env=compiler_environment(executable))
            stdout.append(result.stdout.decode('utf-8', errors='replace'))
            if result.returncode:
                break
        log = '\n'.join(stdout)
        (directory / 'compile.log').write_text(log, encoding='utf-8')
        pdf = directory / 'main.pdf'
        if result.returncode or not pdf.exists():
            pdf.unlink(missing_ok=True)
            return {'ok': False, 'reason': 'XeLaTeX compilation failed; inspect lines starting with ! in compile.log.'}
        missing = list(dict.fromkeys(line.strip() for line in log.splitlines() if 'Missing character:' in line))
        overfull = sum('Overfull \\hbox' in line or 'Overfull \\vbox' in line for line in log.splitlines())
        return {'ok': True, 'missing_glyphs': missing[:50], 'overflow_warnings': overfull}
    except subprocess.TimeoutExpired:
        (directory / 'main.pdf').unlink(missing_ok=True)
        return {'ok': False, 'reason': 'XeLaTeX compilation timed out; check the document or increase COMPILE_TIMEOUT.'}
