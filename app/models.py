from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator


class Block(BaseModel):
    id: str
    page: int
    end_page: int | None = None
    kind: Literal['text', 'heading', 'equation', 'table', 'figure', 'caption', 'byline'] = 'text'
    text: str = ''
    bbox: list[float] | None = None
    asset: str | None = None
    level: int = 1
    cells: list[list[str]] | None = None


class Document(BaseModel):
    title: str = ''
    pages: int
    engine: str
    blocks: list[Block] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    # Original page geometry in points; keeps figure widths faithful in the rebuild.
    page_size: list[float] | None = Field(None, min_length=2, max_length=2)

    @field_validator('page_size')
    @classmethod
    def positive_page(cls, value):
        if value is not None and not all(1 <= item <= 10000 for item in value):
            raise ValueError('Invalid page size')
        return value


class JobOptions(BaseModel):
    target_language: str = Field('', max_length=80)
    glossary: str = Field('', max_length=12000)


class PageBlock(BaseModel):
    kind: Literal['text', 'heading', 'equation', 'table', 'figure', 'caption', 'byline']
    text: str = Field('', max_length=80000)
    bbox: list[float] | None = Field(None, min_length=4, max_length=4)
    level: int = Field(1, ge=1, le=3)
    cells: list[list[str]] | None = None

    @field_validator('cells', mode='before')
    @classmethod
    def blank_table_cells(cls, rows):
        # Vision providers may represent blank or spanning cells as JSON null.
        # Preserve column indices; malformed rows still go through validation.
        if isinstance(rows, list):
            return [[('' if cell is None else cell) for cell in row]
                    if isinstance(row, list) else row for row in rows]
        return rows

    @model_validator(mode='after')
    def validate_content(self):
        import math
        if self.bbox is not None:
            x0, y0, x1, y1 = self.bbox
            if not (all(math.isfinite(v) for v in self.bbox) and 0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000):
                raise ValueError('Invalid normalized bounding box')
        if self.kind == 'table' and not self.cells:
            raise ValueError('A table must contain cells')
        if self.cells and (len(self.cells) > 500 or any(len(row) > 100 for row in self.cells)):
            raise ValueError('Table exceeds structural limits')
        return self


class PageResult(BaseModel):
    blocks: list[PageBlock] = Field(max_length=1000)
    issues: list[str] = Field(default_factory=list, max_length=100)
