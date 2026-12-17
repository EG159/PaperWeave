"""Recover powers of ten only when native PDF typography and surrounding words confirm them."""
import re

COEFFICIENT = re.compile(r'(?<![\w.])(\d+(?:\.\d+)?)\s*[x×]\s*10$')


def scientific_notation_evidence(page):
    matches = []
    for block in page.get_text('dict', flags=0)['blocks']:
        for line in block.get('lines', []):
            spans = line['spans']
            for i in range(1, len(spans)-1):
                exponent = spans[i]['text'].strip()
                if not spans[i]['flags'] & 1 or not re.fullmatch(r'[−+-]?\d{1,3}', exponent):
                    continue
                before, after = spans[i-1]['text'], spans[i+1]['text']
                m = COEFFICIENT.search(before)
                if not m:
                    continue
                left = before[:m.start()].split()[-3:]
                right = after.split()[:3]
                if not left or not right:
                    continue
                # Repeated abstracts can have a flattened cover and a correctly typeset body.
                pat = re.escape(' '.join(left)) + r'\s+' + re.escape(m[1]) + r'\s*[x×]\s*10(?:\^)?' + re.escape(exponent) + r'\s+' + re.escape(' '.join(right))
                pat = pat.replace(r'\ ',r'\s+')
                math = '$' + m[1] + r' \times 10^{' + exponent.replace('−','-') + '}$'
                matches.append((re.compile(pat,re.I),math,m[1],exponent))
    return matches


def restore_scientific_notation(text, evidence):
    for pattern, math, coefficient, exponent in evidence:
        value = re.compile(re.escape(coefficient) + r'\s*[x×]\s*10(?:\^)?' + re.escape(exponent),re.I)
        text = pattern.sub(lambda context: value.sub(lambda _: math,context[0],count=1),text)
    return text
