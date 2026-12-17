import re
import pytest
from app.config import Settings
from app.latex import compile_project, figure_width, is_page_number, safe_math, write_project
from app.models import Block, Document


def document_with(blocks, page_size=None):
    return Document(pages=1, engine='test', blocks=blocks, page_size=page_size)


# --- typeset translation ---------------------------------------------------


def test_blank_line_inside_a_block_stays_a_paragraph_break(tmp_path):
    document = document_with([Block(id='p', page=1, kind='text',
                                    text='第一段结论。\n\n第二段说明。\n同一段的换行。')])
    text = write_project(document, tmp_path, Settings(_env_file=None)).read_text(encoding='utf-8')
    assert '第一段结论。\n\n第二段说明。' in text
    assert '第二段说明。 同一段的换行。' in text
    assert '第一段结论。\n第二段' not in text


def test_figure_keeps_its_share_of_the_original_page(tmp_path):
    wide = Block(id='f1', page=1, kind='figure', bbox=[48, 400, 548, 600])
    half = Block(id='f2', page=1, kind='figure', bbox=[48, 400, 300, 600])
    assert figure_width(wide, document_with([], [595, 842])) == '1.00'
    width = float(figure_width(half, document_with([], [595, 842])))
    assert .4 < width < .6
    assert figure_width(Block(id='f', page=1, kind='figure'), document_with([], [595, 842])) == '.95'


def test_running_page_number_is_left_out_of_the_typeset_body(tmp_path):
    body = Block(id='p', page=1, kind='text', text='正文内容。', bbox=[56, 100, 540, 120])
    footer = Block(id='n', page=1, kind='text', text='12', bbox=[290, 800, 305, 815])
    document = document_with([body, footer], [595, 842])
    assert is_page_number(footer, document)
    path = write_project(document, tmp_path, Settings(_env_file=None))
    text = path.read_text(encoding='utf-8')
    assert '正文内容。' in text
    assert '\n\n12\n\n' not in text
    assert any('page number' in warning for warning in document.warnings)


def test_roman_page_numbers_do_not_match_ordinary_words():
    document = document_with([], [595, 842])
    assert is_page_number(Block(id='r1', page=1, kind='text', text='iv', bbox=[290, 800, 305, 815]), document)
    assert is_page_number(Block(id='r2', page=1, kind='text', text='XII', bbox=[290, 800, 315, 815]), document)
    for word in ('mix', 'MD', 'CD', 'DC', 'MiX'):
        assert not is_page_number(Block(id='w', page=1, kind='text', text=word, bbox=[290, 800, 320, 815]), document)


def test_safe_math_allows_ddagger():
    assert safe_math(r'A^\dagger + B^\ddagger')


def test_body_number_in_the_text_area_is_kept(tmp_path):
    document = document_with([Block(id='p', page=1, kind='text', text='12',
                                    bbox=[56, 300, 70, 316])], [595, 842])
    assert not is_page_number(document.blocks[0], document)


def test_long_table_is_split_with_weighted_columns(tmp_path):
    cells = [[f'row{i}', 'a much longer description column', '0.42'] for i in range(3)]
    document = document_with([Block(id='t', page=1, kind='table', cells=cells)])
    text = write_project(document, tmp_path, Settings(_env_file=None)).read_text(encoding='utf-8')
    widths = [float(value) for value in re.findall(r'p\{\\dimexpr (0\.\d+)\\linewidth', text)]
    assert len(widths) == 3 and sum(widths) == pytest.approx(1.0, abs=.01)
    assert widths[1] > widths[0] and widths[1] > widths[2]


def test_weighted_table_compiles(tmp_path):
    from app.tex_runtime import compiler_path
    if not compiler_path():
        pytest.skip('XeLaTeX not installed')
    cells = [['Method', 'MAE (lower is better)', 'RMSE'], ['Baseline', '0.42', '0.87']]
    document = document_with([Block(id='t', page=1, kind='table', cells=cells)])
    write_project(document, tmp_path, Settings(_env_file=None))
    assert compile_project(tmp_path, Settings(_env_file=None))['ok']


# --- running headers -------------------------------------------------------


def test_a_line_repeated_in_the_page_margin_is_treated_as_page_furniture():
    from app.extract import drop_repeated_margins
    blocks = []
    for page in (1, 2, 3):
        blocks.append(Block(id=f'p{page}-head', page=page, kind='text',
                            text='Journal of Document Reconstruction 12 (2024)', bbox=[56, 20, 330, 33]))
        blocks.append(Block(id=f'p{page}-body', page=page, kind='text',
                            text=f'Body paragraph {page}.', bbox=[56, 100, 540, 120]))
        blocks.append(Block(id=f'p{page}-foot', page=page, kind='text',
                            text='123-126', bbox=[280, 800, 330, 814]))
    document = Document(pages=3, engine='test', blocks=blocks, page_size=[595, 842])
    drop_repeated_margins(document)
    assert [block.id for block in document.blocks] == ['p1-body', 'p2-body', 'p3-body']
    assert any('running header/footer' in warning for warning in document.warnings)


def test_a_repeated_sentence_in_the_text_area_is_never_dropped():
    from app.extract import drop_repeated_margins
    blocks = [Block(id=f'p{page}', page=page, kind='text', text='Continued on the next page.',
                    bbox=[56, 300, 540, 316]) for page in (1, 2, 3)]
    document = Document(pages=3, engine='test', blocks=blocks, page_size=[595, 842])
    drop_repeated_margins(document)
    assert len(document.blocks) == 3 and not document.warnings


def test_a_one_page_document_keeps_its_only_margin_line():
    from app.extract import drop_repeated_margins
    document = Document(pages=1, engine='test', page_size=[595, 842],
                        blocks=[Block(id='p1', page=1, kind='text', text='Short paper header',
                                      bbox=[56, 20, 300, 33])])
    drop_repeated_margins(document)
    assert len(document.blocks) == 1
