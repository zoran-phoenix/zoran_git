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


@pytest.mark.parametrize('original,crop,conflict,expected', [
    ('BlueBay Ltd', 'Blue Bay Ltd', None, 'Blue Bay Ltd'),
    ('\u88c5\u7bb1RedBox', '\u88c5\u7bb1 Red Box', None, '\u88c5\u7bb1 Red Box'),
    ('Blue Bay', 'BlueBay', None, 'Blue Bay'),  # Never drop an existing boundary.
    ('Blue Bay', 'Bl ueB ay', None, 'Blue Bay'),  # More, but shifted.
    ('BlueBay', 'Blue Boy', None, 'BlueBay'),
    ('BlueBay', 'blue Bay', None, 'BlueBay'),
    ('1250', '12 50', None, '1250'),
    ('BlueBay', 'Blue Bay', 'second_reading', 'BlueBay'),
    ('BlueBay', 'Blue Bay', 'second_token', 'BlueBay'),
    ('BlueBay', 'Blue Bay', 'other_table', 'BlueBay'),
    ('BlueBay', 'Blue Bay', 'crossing', 'BlueBay'),
    ('BlueBay', 'Blue Bay', 'sliver', 'BlueBay'),
    ('BlueBay', 'Blue Bay', 'other_cell', 'BlueBay'),
])
def test_table_spacing_keeps_page_geometry_and_requires_unique_same_cell(monkeypatch, original, crop,
                                                                       conflict, expected):
    from types import SimpleNamespace

    import numpy as np
    from app import ocr

    source = [([25, 40, 55, 60], ('Label', 1)), ([65, 40, 110, 60], (original, 1))]
    if conflict == 'second_token':
        source.append(([100, 42, 115, 59], ('extra', 1)))
    text = SimpleNamespace(ocr=lambda *_a, **_k: [source])
    grid = [{'bbox': [20, 20, 120, 100], 'text': ' '.join(t[1][0] for t in source)},
            {'bbox': [120, 20, 200, 100], 'text': ''}]
    monkeypatch.setattr(ocr, 'ruled_cells', lambda *_: grid)
    bounds = [64, 39, 111, 61]
    if conflict == 'crossing':
        bounds[2] = 125
    if conflict == 'sliver':
        bounds = [109, 39, 118, 61]
    if conflict == 'other_cell':
        bounds = [130, 40, 160, 60]
        grid[1]['text'] = 'occupied'
    parts = [(bounds, crop)]
    if conflict == 'second_reading':
        parts.append(([63, 39, 70, 60], 'other'))
    table = {'type': 'table', 'bbox': [0, 0, 200, 110], 'res': {
        'html': '<table/>', 'boxes': [b for b, _ in parts], 'rec_res': [(t, 1) for _, t in parts]}}
    tables = [table, table] if conflict == 'other_table' else [table]
    monkeypatch.setattr(ocr, 'engines', lambda: (text, lambda *_a, **_k: tables))

    page = ocr.page_result(np.zeros((140, 240, 3), dtype=np.uint8), 1)
    ocr.validate_ocr({'schema_version': 1, 'pages': [page]})
    assert len(page['tokens']) == len(source)
    assert page['tokens'][1] == {'id': 'p1-t2', 'text': expected, 'bbox': [65, 40, 110, 60]}
    result = page['tables'][0]
    assert result['token_ids'] == [t['id'] for t in page['tokens']]
    assert result['text_regions'][0] == {'bbox': bounds, 'text': crop}
    assert result['cells'][0]['text'] == 'Label ' + expected + (' extra' if conflict == 'second_token' else '')


@pytest.mark.parametrize('case', ['same', 'conflict', 'ambiguous', 'safe', 'clipped', 'clipped_ink'])
def test_development_recrop_only_accepts_unique_same_cell_reading(case):
    import numpy as np
    from app.ocr import refine_boundary_cells

    qty = {'bbox': [1, 20, 20, 40], 'text': '12'}
    unit = {'bbox': [20, 20, 50, 40], 'text': 'pcs'}
    token = {'id': 'p1-t1', 'text': 'pcs', 'bbox': [19, 25, 40, 35] if case != 'safe' else [22, 25, 40, 35]}
    table = {'cells': [{'bbox': [20, 1, 50, 20], 'text': '单位 Unit'}, qty, unit],
             'token_ids': ['p1-t1']}
    if case == 'ambiguous':
        table['cells'].append(dict(unit))
    page = {'tokens': [token], 'tables': [table]}
    points = [(1, 1), (12, 1), (12, 7), (1, 7)]
    calls = []
    def read(crop, *, cls):
        assert not cls and crop.shape[1] < 30
        calls.append(crop.shape)
        if case in {'clipped', 'clipped_ink'} and len(calls) == 2:
            return [[([(0, 1), (12, 1), (12, 7), (0, 7)], ('PCS', 0.99))]]
        return [[(points, ('box' if case == 'conflict' and len(calls) == 2 else 'PCS', 0.99))]]
    old = token['bbox'][:]
    pixels = np.full((50, 60, 3), 255, dtype='uint8')
    if case == 'clipped_ink':
        pixels[24:32, 24] = 0
    edits = refine_boundary_cells(pixels, page, read)
    if case in {'same', 'clipped'}:
        assert len(calls) == 2 and edits == ['p1-t1']
        assert 20 < token['bbox'][0] < token['bbox'][2] < 50
    else:
        assert not edits and token['bbox'] == old
    assert token['text'] == 'pcs' and token['id'] == 'p1-t1'



@pytest.mark.parametrize(("case", "corrected"), [
    ("currency", True), ("amount", True), ("valid_currency", False),
    ("valid_amount", False), ("conflicting_crop", False),
    ("crosses_cell", False), ("another_row", False), ("low_confidence", False),
])
def test_confirmed_table_reads_correct_only_invalid_same_cell_values(case, corrected):
    import numpy as np
    from app.ocr import refine_invalid_cell_values

    currency = case in {"currency", "valid_currency"}
    old = {"valid_currency": "EUR", "valid_amount": "69"}.get(case, "asn" if currency else "ε9")
    value = "USD" if currency else "63"
    token = {"id": "p1-t2", "text": old, "bbox": [30, 35, 46, 45]}
    label = {"id": "p1-t1", "text": "币种 Currency", "bbox": [5, 35, 27, 45]}
    cell = {"bbox": [2, 30, 51, 55], "text": label["text"] + " " + old if currency else old}
    region = {"bbox": [31, 36, 45, 44], "text": value}
    if case == "crosses_cell":
        region["bbox"][2] = 53
    heading = {"bbox": [2, 2, 51, 29], "text": "行金额 Amount"}
    if case == "another_row":
        heading["bbox"] = [2, 55, 51, 75]
    neighbor = {"bbox": [51, 30, 70, 55], "text": ""}
    tokens = [label, token] if currency else [token]
    table = {
        "cells": [heading, cell, neighbor],
        "text_regions": [region],
        "token_ids": [t["id"] for t in tokens],
    }
    reads = []

    def read(crop, *, det, rec, cls):
        assert not det and rec and not cls
        reads.append(crop.shape)
        text = "64" if case == "conflicting_crop" and len(reads) == 2 else value
        return [[(text, 0.7 if case == "low_confidence" else 0.99)]]

    refine_invalid_cell_values(np.full((80, 80, 3), 255, dtype="uint8"),
                               {"tokens": tokens, "tables": [table]}, read)
    assert token["text"] == (value if corrected else old)
    assert token["bbox"] == [30, 35, 46, 45] and token["id"] == "p1-t2"
    assert cell["text"] == ((label["text"] + " " if currency else "") + token["text"])
    if corrected:
        assert len(reads) == 2



@pytest.mark.parametrize(("case", "expected"), [
    ("agreement", "合成蓝色垫片 DEV Washer 8"),
    ("conflict", "合成蓝色垫片DEVWasher8"),
    ("changed_character", "合成蓝色垫片DEVWasher8"),
    ("moved_space", "合成蓝色垫片DEVW asher8"),
    ("repeated_space", "合成蓝色垫片DEVWasher8"),
    ("low_confidence", "合成蓝色垫片DEVWasher8"),
    ("neighbor", "合成蓝色垫片DEVWasher8"),
    ("no_heading", "合成蓝色垫片DEVWasher8"),
    ("second_token", "合成蓝色垫片DEVWasher8"),
])
def test_development_recrop_restores_only_confirmed_description_spaces(case, expected):
    import numpy as np
    from app.ocr import refine_description_spacing

    original = "合成蓝色垫片DEVW asher8" if case == "moved_space" else "合成蓝色垫片DEVWasher8"
    corrected = "合成蓝色垫片 DEV Washer 8"
    bounds = [7, 35, 76 if case == "neighbor" else 69, 55]
    token = {"id": "p1-t1", "text": original, "bbox": bounds}
    cell = {"bbox": [2, 30, 75, 60], "text": original}
    heading = {"bbox": [2, 2, 75, 29], "text": "品名 Description" if case != "no_heading" else "附注"}
    neighbor = {"bbox": [75, 30, 95, 60], "text": ""}
    tokens = [token]
    if case == "second_token":
        tokens.append({"id": "p1-t2", "text": "X", "bbox": [70, 45, 74, 54]})
    table = {"cells": [heading, cell, neighbor], "text_regions": [], "token_ids": ["p1-t1"]}
    calls = []

    def read(crop, *, det, rec, cls):
        assert not det and rec and not cls
        calls.append(crop.shape)
        text = corrected
        if case == "conflict" and len(calls) == 2:
            text = "合成蓝色垫片DEV Washer 8"
        elif case == "changed_character":
            text = "合成蓝色垫片 DEV Washer 9"
        elif case == "repeated_space":
            text = "合成蓝色垫片  DEV Washer 8"
        return [[(text, 0.7 if case == "low_confidence" else 0.99)]]

    refine_description_spacing(np.full((80, 100, 3), 255, dtype="uint8"),
                               {"tokens": tokens, "tables": [table]}, read)
    assert token == {"id": "p1-t1", "text": expected, "bbox": bounds}
    assert cell["text"] == expected
    if case == "agreement":
        assert len(calls) == 2 and calls[0] != calls[1]
    if case in {"neighbor", "no_heading", "second_token"}:
        assert not calls


@pytest.mark.parametrize("confirmation", ["agrees", "disagrees", "crosses", "low_confidence"])
def test_price_recrop_requires_table_region_and_two_agreeing_reads(confirmation):
    import numpy as np
    from app.ocr import refine_boundary_cells

    token = {"id": "t1", "text": "113", "bbox": [19, 19, 42, 36]}
    price = {"bbox": [20, 20, 50, 45], "text": "113"}
    table = {
        "cells": [{"bbox": [20, 0, 50, 20], "text": "单价 Price"}, price,
                  {"bbox": [0, 20, 20, 45], "text": "1430"}],
        "text_regions": [{"bbox": [18 if confirmation == "crosses" else 22, 23, 37, 34], "text": "13"}],
        "token_ids": ["t1"],
    }
    calls = []

    def read(crop, *, cls):
        assert not cls
        calls.append(crop.shape)
        points = [(1, 1), (12, 1), (12, 7), (1, 7)]
        value = "18" if confirmation == "disagrees" and len(calls) == 2 else "13"
        confidence = 0.8 if confirmation == "low_confidence" and len(calls) == 2 else 0.99
        return [[(points, (value, confidence))]]

    page = {"tokens": [token], "tables": [table]}
    changed = refine_boundary_cells(np.full((55, 60, 3), 255, dtype="uint8"), page, read)
    if confirmation == "agrees":
        assert changed == ["t1"] and len(calls) == 2
        assert token["text"] == price["text"] == "13"
        assert token["bbox"] == [23, 23, 34, 29]
    else:
        assert not changed and token["text"] == price["text"] == "113"
        assert token["bbox"] == [19, 19, 42, 36]
