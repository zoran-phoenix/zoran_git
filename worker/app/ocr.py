"""CPU-only OCR evidence in upright page coordinates (PDF render: 144 DPI)."""
import logging
import re
import hashlib
import json
from functools import lru_cache
from itertools import accumulate
from math import ceil, floor
from pathlib import Path
from threading import Lock
from time import monotonic

# OpenCV must load before Paddle 2.6's bundled native libraries on this image.
import cv2
import fitz
import numpy as np
from PIL import Image, ImageOps

from app.contract import validate_ocr

log = logging.getLogger(__name__)
_inference = Lock()


@lru_cache(maxsize=1)
def engines():
    import paddle.inference as inference
    from paddleocr import PaddleOCR, PPStructure

    create_predictor = inference.create_predictor
    manifest = json.loads(Path('/app/worker/model-hashes.json').read_text())

    def cpu_predictor(config):
        # Upstream downloads first; verify the entire model before native loading.
        model_dir = Path(config.prog_file()).parent
        entries = [(Path.home() / '.paddleocr' / relative, expected)
                   for relative, expected in manifest.items()
                   if (Path.home() / '.paddleocr' / relative).parent == model_dir]
        if not entries:
            raise ValueError('Model absent from integrity manifest')
        for model, expected in entries:
            if hashlib.sha256(model.read_bytes()).hexdigest() != expected:
                raise ValueError(f'Model integrity mismatch: {model.name}')
        # Paddle 2.6.2 self-attention IR fusion raises SIGILL on the tested CPU.
        config.delete_pass('self_attention_fuse_pass')
        return create_predictor(config)

    options = dict(use_gpu=False, lang='ch', show_log=False, cpu_threads=2,
                   enable_mkldnn=False)
    start = monotonic()
    inference.create_predictor = cpu_predictor
    try:
        text = PaddleOCR(**options, use_angle_cls=True)
        # PPStructure downloads a formula model even when disabled; this unused
        # slot reuses installed files without loading a formula predictor.
        rec_dir = str(Path.home() / '.paddleocr/whl/rec/ch/ch_PP-OCRv4_rec_infer')
        structure = PPStructure(**options, layout=True, table=True, ocr=True,
                                formula=False, formula_model_dir=rec_dir)
    finally:
        inference.create_predictor = create_predictor
    log.info('models_initialized seconds=%.3f', monotonic() - start)
    return text, structure


def box(points, width, height):
    values = np.asarray(points).reshape(-1, 2)
    return [max(0, float(values[:, 0].min())), max(0, float(values[:, 1].min())),
            min(width, float(values[:, 0].max())), min(height, float(values[:, 1].max()))]


def contains_center(bounds, box):
    a, b, c, d = box
    return bounds[0] < (a + c) / 2 < bounds[2] and bounds[1] < (b + d) / 2 < bounds[3]


def cell_text(bounds, tokens):
    content = sorted((t for t in tokens if contains_center(bounds, t['bbox'])),
                     key=lambda t: (t['bbox'][1], t['bbox'][0]))
    return ' '.join(t['text'] for t in content)


def ruled_cells(image, tokens):
    # OpenCV 4.11 morph_lines_detection: directional opening removes text.
    gray = cv2.bitwise_not(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                   cv2.THRESH_BINARY, 15, -2)
    height, width = gray.shape
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
                                 cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, width // 30), 1)))
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
                               cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(1, height // 30))))
    contours, hierarchy = cv2.findContours(horizontal | vertical, cv2.RETR_CCOMP,
                                           cv2.CHAIN_APPROX_SIMPLE)
    cells = []
    if hierarchy is None:
        return cells
    for contour, relation in zip(contours, hierarchy[0], strict=True):
        if relation[3] < 0:
            continue  # Only enclosed holes in the ruled-line mask are cells.
        x, y, w, h = cv2.boundingRect(contour)
        bounds = [x, y, x + w, y + h]
        cells.append({'bbox': bounds, 'text': cell_text(bounds, tokens)})
    return sorted(cells, key=lambda c: (c['bbox'][1], c['bbox'][0]))


def overlaps(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def extends_word_spacing(original, spaced):
    if (original != original.strip() or "  " in original or "  " in spaced
            or original.replace(" ", "") != spaced.replace(" ", "")):
        return False
    # Every existing separator must stay at its position in the unspaced string.
    original_breaks = set(accumulate(map(len, original.split(" "))))
    return original_breaks < set(accumulate(map(len, spaced.split(" "))))


def restore_table_spacing(grid, tokens, tables):
    """Keep page references; only a matching table crop may add word boundaries."""
    regions = [(table, r) for table in tables for r in table['text_regions']]
    for table, region in regions:
        spaced = region['text'].strip()
        if ' ' not in spaced or '  ' in spaced or not any(c.isalpha() for c in spaced):
            continue
        box = region['bbox']
        matches = [t for t in tokens if overlaps(box, t['bbox'])]
        if len(matches) != 1:
            continue
        token = matches[0]
        old = token['text']
        if not extends_word_spacing(old, spaced):
            continue
        bounds = token['bbox']
        if not (contains_center(box, bounds) and contains_center(bounds, box)):
            continue
        if sum(overlaps(bounds, r['bbox']) for _, r in regions) != 1:
            continue
        cells = [c for c in grid if overlaps(c['bbox'], bounds) or overlaps(c['bbox'], box)]
        if len(cells) != 1 or cells[0] not in table['cells'] or token['id'] not in table['token_ids']:
            continue
        cell = cells[0]
        left, top, right, bottom = cell['bbox']
        if not all(left <= a < c <= right and top <= b < d <= bottom for a, b, c, d in (box, bounds)):
            continue
        token['text'] = spaced
        cell['text'] = cell_text(cell['bbox'], tokens)



def refine_boundary_cells(image, page, read):
    """Verify crossed Unit, Packed and Price boxes against same-cell crops."""
    prices = {'单价', 'price', '单价price'}
    headings = {'单位', 'unit', '单位unit', '装箱数', 'packed', '装箱数packed'} | prices
    tokens = page['tokens']
    tables = page['tables']
    cells = [c for table in tables for c in table['cells']]
    changed = []
    for token in tokens:
        bounds = token['bbox']
        crossed = [c for c in cells if overlaps(c['bbox'], bounds)]
        owners = [c for c in crossed if contains_center(c['bbox'], bounds)]
        if len(crossed) < 2 or len(owners) != 1:
            continue
        cell = owners[0]
        if not token['text'].strip() or cell['text'].strip() != token['text'].strip():
            continue
        if any(other is not token and contains_center(cell['bbox'], other['bbox']) for other in tokens):
            continue
        table, = (t for t in tables if any(c is cell for c in t['cells']))
        left, top, right, bottom = cell['bbox']
        matching_headers = [c for c in table['cells']
                            if c['bbox'][::2] == cell['bbox'][::2] and c['bbox'][3] <= top
                            and ''.join(c['text'].split()).casefold() in headings]
        if len(matching_headers) != 1 or token['id'] not in table['token_ids'] or min(right-left, bottom-top) < 16:
            continue
        expected = token['text'].strip()
        region = None
        if ''.join(matching_headers[0]['text'].split()).casefold() in prices:
            regions = [r for r in table['text_regions'] if overlaps(r['bbox'], cell['bbox'])]
            if len(regions) == 1:
                candidate = regions[0]
                a, b, c, d = candidate['bbox']
                reading = candidate['text'].strip()
                if (left <= a < c <= right and top <= b < d <= bottom and overlaps(bounds, candidate['bbox'])
                        and re.fullmatch(r'[+-]?[0-9]+(?:\.[0-9]+)?', reading)):
                    expected, region = reading, candidate
        readings = []
        for margin in (2, 4):
            x, y = int(left) + margin, int(top) + margin
            crop = image[y:int(bottom)-margin, x:int(right)-margin]
            result = read(np.ascontiguousarray(crop), cls=False)
            if not result or not result[0] or len(result[0]) != 1:
                break
            points, (value, confidence) = result[0][0]
            if value.strip().casefold() != expected.casefold() or confidence < 0.9:
                break
            a, b, c, d = box(points, crop.shape[1], crop.shape[0])
            if not (a < c and b < d):
                break
            if not (0 < a < c < crop.shape[1] and 0 < b < d < crop.shape[0]):
                # The tight confirmation crop may hit detector padding, not actual ink.
                # Never use a clipped box as the replacement.
                edge = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                if not readings or min(edge[0].min(), edge[-1].min(), edge[:, 0].min(), edge[:, -1].min()) < 128:
                    break
            readings.append([a+x, b+y, c+x, d+y])
        if len(readings) != 2 or not overlaps(*readings) or not all(overlaps(bounds, r) for r in readings):
            continue
        if region is not None and not all(overlaps(region['bbox'], r) for r in readings):
            continue
        new = readings[0]
        if any(c is not cell and overlaps(c['bbox'], new) for c in cells):
            continue
        token['bbox'] = new
        if region is not None:
            token['text'] = cell['text'] = expected
        changed.append(token['id'])
    return changed


def refine_invalid_cell_values(image, page, read):
    """Use confirmed cell crops to repair unreadable currency and line amounts in development."""
    currencies = {"USD", "CNY", "EUR", "GBP", "JPY", "HKD", "SGD", "AUD", "CAD", "CHF", "KRW", "NZD", "TWD"}
    currency_labels = {"币种", "币种currency", "currency"}
    amount_labels = {"行金额", "行金额amount", "amount"}

    def label(text):
        return "".join(text.split()).casefold()

    tokens = page["tokens"]
    cells = [cell for table in page["tables"] for cell in table["cells"]]
    regions = [(table, region) for table in page["tables"] for region in table["text_regions"]]
    for table, region in regions:
        value = region["text"].strip()
        is_currency = value in {"USD", "CNY"}
        if not is_currency and not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
            continue
        bounds = region["bbox"]
        matches = [token for token in tokens if overlaps(bounds, token["bbox"])]
        if len(matches) != 1:
            continue
        token = matches[0]
        original = token["bbox"]
        if token["id"] not in table["token_ids"] or not (
            contains_center(bounds, original) and contains_center(original, bounds)
        ):
            continue
        if sum(overlaps(original, other["bbox"]) for _, other in regions) != 1:
            continue
        owners = [cell for cell in cells if overlaps(cell["bbox"], bounds) or overlaps(cell["bbox"], original)]
        if len(owners) != 1 or owners[0] not in table["cells"]:
            continue
        cell = owners[0]
        left, top, right, bottom = cell["bbox"]
        if not all(left <= x < r <= right and top <= y < b <= bottom for x, y, r, b in (original, bounds)):
            continue

        old = token["text"].strip()
        peers = [peer for peer in tokens if peer is not token and overlaps(cell["bbox"], peer["bbox"])]
        if is_currency:
            if old.upper() in currencies or re.fullmatch(r"[A-Z]{3}", old):
                continue
            if len(peers) != 1 or label(peers[0]["text"]) not in currency_labels:
                continue
            label_left, label_top, label_right, label_bottom = peers[0]["bbox"]
            value_left, value_top, value_right, value_bottom = original
            before_value = label_right <= value_left and max(label_top, value_top) < min(label_bottom, value_bottom)
            above_value = label_bottom <= value_top and max(label_left, value_left) < min(label_right, value_right)
            if not (left <= label_left < label_right <= right and top <= label_top < label_bottom <= bottom
                    and (before_value or above_value)):
                continue
        else:
            # Preserve anything that may be a legitimate amount, including currency symbols.
            if peers or re.fullmatch(r"[A-Za-z0-9\s.,()+¥$€£-]+", old):
                continue
            headings = [other for other in table["cells"] if other["bbox"][::2] == cell["bbox"][::2]
                        and other["bbox"][3] <= top and label(other["text"]) in amount_labels]
            if len(headings) != 1:
                continue

        x, y = (floor(min(original[i], bounds[i])) for i in (0, 1))
        r, b = (ceil(max(original[i], bounds[i])) for i in (2, 3))
        padding = max(1, ceil((b - y) / 10))
        for margin in (0, padding):
            crop = image[max(ceil(top), y - margin):min(floor(bottom), b + margin),
                         max(ceil(left), x - margin):min(floor(right), r + margin)]
            result = read(np.ascontiguousarray(crop), det=False, rec=True, cls=False)
            if not result or not result[0] or len(result[0]) != 1:
                break
            text, confidence = result[0][0]
            if text.strip() != value or confidence < 0.9:
                break
        else:
            token["text"] = value
            cell["text"] = cell_text(cell["bbox"], tokens)


def refine_description_spacing(image, page, read):
    """Confirm word spaces with two close crops of one description token."""
    description_labels = {"description", "品名", "品名description", "商品描述", "商品描述description"}
    tokens = page["tokens"]
    cells = [cell for table in page["tables"] for cell in table["cells"]]
    for table in page["tables"]:
        for cell in table["cells"]:
            left, top, right, bottom = cell["bbox"]
            headings = [other for other in table["cells"]
                        if other["bbox"][::2] == cell["bbox"][::2] and other["bbox"][3] <= top
                        and "".join(other["text"].split()).casefold() in description_labels]
            if len(headings) != 1:
                continue
            matches = [token for token in tokens if overlaps(cell["bbox"], token["bbox"])]
            if len(matches) != 1:
                continue
            token = matches[0]
            if token["id"] not in table["token_ids"] or not re.search(r"[A-Za-z]{2}", token["text"]):
                continue
            if sum(overlaps(other["bbox"], token["bbox"]) for other in cells) != 1:
                continue
            x, y, r, b = token["bbox"]
            if not (left <= x < r <= right and top <= y < b <= bottom):
                continue

            confirmed = []
            # Keep both crops tight around the token so the recognition canvas does not truncate it.
            for ratio in (0.05, 0.20):
                pad = ceil((b - y) * ratio)
                crop = image[max(ceil(top), floor(y) - pad):min(floor(bottom), ceil(b) + pad),
                             max(ceil(left), floor(x) - pad):min(floor(right), ceil(r) + pad)]
                if not crop.size:
                    break
                doubled = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
                result = read(np.ascontiguousarray(doubled), det=False, rec=True, cls=False)
                if not result or not result[0] or len(result[0]) != 1:
                    break
                value, confidence = result[0][0]
                value = value.strip()
                if confidence < 0.9 or not extends_word_spacing(token["text"], value):
                    break
                confirmed.append(value)
            if len(confirmed) == 2 and confirmed[0] == confirmed[1]:
                token["text"] = confirmed[0]
                cell["text"] = cell_text(cell["bbox"], tokens)


def page_result(image, number, *, development_cell_recrop=False):
    text, structure = engines()
    height, width = image.shape[:2]
    if width * height > 25_000_000:
        raise ValueError('Rendered page exceeds 25MP')
    result = text.ocr(image, cls=True)
    tokens = []
    if result[0] is not None:
        for points, (content, confidence) in result[0]:
            tokens.append({'id': f'p{number}-t{len(tokens) + 1}', 'text': content,
                           'bbox': box(points, width, height)})
    tables = []
    grid = ruled_cells(image, tokens)
    for region in structure(image, return_ocr_result_in_table=True):
        if region['type'] == 'table':
            x1, y1, x2, y2 = region['bbox']
            refs = [t['id'] for t in tokens
                    if x1 <= (t['bbox'][0] + t['bbox'][2]) / 2 <= x2
                    and y1 <= (t['bbox'][1] + t['bbox'][3]) / 2 <= y2]
            text_regions = []
            for points, (content, confidence) in zip(region['res']['boxes'], region['res']['rec_res'], strict=True):
                a, b, c, d = points
                text_regions.append({'text': content, 'bbox': [a + x1, b + y1, c + x1, d + y1]})
            cells = [c for c in grid if x1 <= (c['bbox'][0] + c['bbox'][2]) / 2 <= x2
                     and y1 <= (c['bbox'][1] + c['bbox'][3]) / 2 <= y2]
            tables.append({'bbox': [x1, y1, x2, y2], 'html': region['res']['html'],
                           'token_ids': refs, 'cells': cells, 'text_regions': text_regions})
    restore_table_spacing(grid, tokens, tables)
    # Only an unambiguous table-crop reading can supply missing page-token evidence.
    for cell in grid:
        if cell['text']:
            continue
        owners = [table for table in tables if cell in table['cells']]
        if len(owners) != 1:
            continue
        table = owners[0]
        bounds = cell['bbox']
        readings = [r for r in table['text_regions'] if r['text'].strip() and overlaps(bounds, r['bbox'])]
        if len(readings) != 1:
            continue
        reading = readings[0]
        if not contains_center(bounds, reading['bbox']):
            continue
        if any(overlaps(reading['bbox'], other['bbox']) for other in grid if other is not cell):
            continue
        if any(overlaps(reading['bbox'], token['bbox']) for token in tokens):
            continue
        token_id = f'p{number}-t{len(tokens) + 1}'
        tokens.append({'id': token_id, **reading})
        table['token_ids'].append(token_id)
        cell['text'] = reading['text']
    page = {'page': number, 'width': width, 'height': height, 'tokens': tokens, 'tables': tables}
    if development_cell_recrop:
        refine_boundary_cells(image, page, text.ocr)
        refine_invalid_cell_values(image, page, text.ocr)
        refine_description_spacing(image, page, text.ocr)
    return page


def recognize(path: str, *, development_cell_recrop=False) -> dict:
    source = Path(path)
    with source.open('rb') as stream:
        is_pdf = stream.read(5) == b'%PDF-'
    start = monotonic()
    with _inference:
        pages = []
        if is_pdf:
            with fitz.open(source) as document:
                if document.needs_pass or not 1 <= len(document) <= 20:
                    raise ValueError('Encrypted, empty or oversized PDF')
                for number, page in enumerate(document, 1):
                    if page.rect.width * page.rect.height * 4 > 25_000_000:
                        raise ValueError('Rendered page exceeds 25MP')
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), colorspace=fitz.csRGB, alpha=False)
                    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                    pages.append(page_result(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), number,
                                             development_cell_recrop=development_cell_recrop))
        else:
            with Image.open(source) as original:
                if original.width * original.height > 25_000_000:
                    raise ValueError('Image exceeds 25MP')
                rgb = np.asarray(ImageOps.exif_transpose(original).convert('RGB'))
                pages.append(page_result(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), 1,
                                         development_cell_recrop=development_cell_recrop))
        result = {'schema_version': 1, 'pages': pages}
        validate_ocr(result)
    log.info('ocr pages=%s seconds=%.3f', len(pages), monotonic() - start)
    return result
