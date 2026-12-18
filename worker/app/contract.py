import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA = json.loads(Path('/app/contracts/job-v1.schema.json').read_text())


def validate_envelope(value):
    Draft202012Validator(SCHEMA, format_checker=FormatChecker()).validate(value)


def validate_ocr(value):
    Draft202012Validator({'$defs': SCHEMA['$defs'], '$ref': '#/$defs/ocr'}).validate(value)
    ids = set()
    for page in value['pages']:
        for token in page['tokens']:
            x1, y1, x2, y2 = token['bbox']
            if not (0 <= x1 < x2 <= page['width'] and 0 <= y1 < y2 <= page['height']):
                raise ValueError('Token outside page')
            if token['id'] in ids:
                raise ValueError('Duplicate token identity')
            ids.add(token['id'])
        page_ids = {token['id'] for token in page['tokens']}
        for table in page['tables']:
            if not set(table['token_ids']) <= page_ids:
                raise ValueError('Table references unknown tokens')
            for region in [table, *table['cells'], *table['text_regions']]:
                x1, y1, x2, y2 = region['bbox']
                if not (0 <= x1 < x2 <= page['width'] and 0 <= y1 < y2 <= page['height']):
                    raise ValueError('Table evidence outside page')
