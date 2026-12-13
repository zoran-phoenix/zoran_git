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
            sku = next(cell for table in page['tables'] for cell in table['cells']
                       if cell['text'] == 'SKU-001')
            # Grid geometry must enclose the text with the actual ruled borders.
            token = next(t for t in tokens if t['text'] == 'SKU-001')
            assert sku['bbox'][0] < token['bbox'][0] - 10
            assert sku['bbox'][2] > token['bbox'][2] + 10
            assert sku['bbox'][1] < token['bbox'][1] - 5
            assert sku['bbox'][3] > token['bbox'][3] + 5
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


def test_model_integrity_checked_before_predictor(monkeypatch):
    import paddle.inference as inference
    from app import ocr

    ocr.engines.cache_clear()
    original_read = Path.read_bytes

    def corrupt(path):
        if '.paddleocr' in path.parts:
            return b'corrupt-model'
        return original_read(path)

    def forbidden(config):
        pytest.fail('predictor loaded before model integrity check')

    monkeypatch.setattr(Path, 'read_bytes', corrupt)
    monkeypatch.setattr(inference, 'create_predictor', forbidden)
    with pytest.raises(ValueError, match='Model integrity mismatch'):
        ocr.engines()


@pytest.mark.parametrize('scale', [1, 2])
def test_grid_comes_from_borders_and_combines_tokens(scale):
    import cv2
    import numpy as np
    from app.ocr import ruled_cells

    image = np.full((300 * scale, 500 * scale, 3), 255, dtype=np.uint8)
    tokens = [{'text': text, 'bbox': [v * scale for v in bounds]}
              for text, bounds in [('part', [50, 50, 90, 70]),
                                   ('one', [100, 50, 140, 70]),
                                   ('two', [270, 160, 310, 180])]]
    assert ruled_cells(image, tokens) == [], 'text regions cannot invent a grid'
    for x in (20, 240, 470):
        cv2.line(image, (x * scale, 20 * scale), (x * scale, 270 * scale), (0, 0, 0), 3)
    for y in (20, 140, 270):
        cv2.line(image, (20 * scale, y * scale), (470 * scale, y * scale), (0, 0, 0), 3)
    cells = ruled_cells(image, tokens)
    assert len(cells) == 4
    assert [cell['text'] for cell in cells] == ['part one', '', '', 'two']
    assert all(cell['bbox'][2] - cell['bbox'][0] > 200 * scale for cell in cells)


@pytest.mark.parametrize('regions,recover', [
    ([(99, 40, 130, 60, 'pcs')], True),  # Touches the border, not the next cell.
    ([(95, 40, 130, 60, 'pcs')], False),  # Crosses the border.
    ([(110, 40, 130, 60, 'a'), (150, 40, 170, 60, 'b')], False),
    ([(110, 40, 130, 60, ' ')], False),
])
def test_only_unambiguous_table_text_becomes_missing_cell_evidence(monkeypatch, regions, recover):
    from types import SimpleNamespace

    import numpy as np
    from app import ocr

    text = SimpleNamespace(ocr=lambda *_a, **_k: [[([30, 40, 60, 60], ('old', 1))]])
    grid = [{'bbox': [20, 20, 99, 120], 'text': 'old'}, {'bbox': [100, 20, 200, 120], 'text': ''}]
    monkeypatch.setattr(ocr, 'ruled_cells', lambda *_: grid)
    readings = [(30, 40, 60, 60, 'conflict'), *regions]
    table = {'type': 'table', 'bbox': [20, 20, 200, 120], 'res': {
        'html': '<table/>', 'boxes': [[a - 20, b - 20, c - 20, d - 20] for a, b, c, d, _ in readings],
        'rec_res': [(r[-1], 1) for r in readings]}}
    monkeypatch.setattr(ocr, 'engines', lambda: (text, lambda *_a, **_k: [table]))

    page = ocr.page_result(np.zeros((160, 240, 3), dtype=np.uint8), 2)
    ocr.validate_ocr({'schema_version': 1, 'pages': [page]})
    expected = [{'id': 'p2-t1', 'text': 'old', 'bbox': [30, 40, 60, 60]}]
    if recover:
        expected.append({'id': 'p2-t2', 'text': 'pcs', 'bbox': [99, 40, 130, 60]})
    assert page['tokens'] == expected
    assert page['tables'][0]['token_ids'] == [t['id'] for t in expected]
    assert [c['text'] for c in page['tables'][0]['cells']] == ['old', 'pcs' if recover else '']
