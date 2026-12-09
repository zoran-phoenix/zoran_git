import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SAMPLES = Path('/app/samples/development/ocr-smoke')


def test_real_chinese_english_table_and_multipage():
    from app.ocr import recognize

    results = {name: recognize(str(SAMPLES / name)) for name in (
        'invoice.png', 'invoice.jpg', 'two-pages.pdf', 'rotated-exif.jpg')}
    schema = json.loads(Path('/app/contracts/job-v1.schema.json').read_text())
    validator = Draft202012Validator({'$defs': schema['$defs'], '$ref': '#/$defs/ocr'})
    for result in results.values():
        validator.validate(result)
        for page in result['pages']:
            assert page['width'] > 0 and page['height'] > 0
            tokens = page['tokens']
            text = ''.join(t['text'] for t in tokens)
            assert '商业发票' in text
            assert 'Invoice' in text
            assert 'SKU-001' in text
            assert all(len(t['bbox']) == 4 for t in tokens)
            assert len({t['id'] for t in tokens}) == len(tokens)
            assert all(0 <= t['bbox'][0] < t['bbox'][2] <= page['width']
                       and 0 <= t['bbox'][1] < t['bbox'][3] <= page['height'] for t in tokens)
            assert page['tables'], 'real table/layout inference must detect the table'
            assert any('SKU-001' in table['html'] for table in page['tables'])
            assert any(cell['text'] == 'SKU-001'
                       for table in page['tables']
                       for cell in table['cells'])
    assert len(results['two-pages.pdf']['pages']) == 2
    upright = results['invoice.jpg']['pages'][0]
    oriented = results['rotated-exif.jpg']['pages'][0]
    assert (upright['width'], upright['height']) == (oriented['width'], oriented['height'])


@pytest.mark.parametrize('name,data', [('empty.png', b''), ('bad.pdf', b'%PDF-1.7\nbroken'),
                                      ('bad.png', b'not an image')])
def test_invalid_input_raises(tmp_path, name, data):
    from app.ocr import recognize

    path = tmp_path / name
    path.write_bytes(data)
    with pytest.raises(Exception):
        recognize(str(path))
