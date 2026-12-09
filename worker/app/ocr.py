"""CPU-only OCR evidence in upright page coordinates (PDF render: 144 DPI)."""
import logging
import hashlib
import json
from functools import lru_cache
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

    def cpu_predictor(config):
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
        manifest = json.loads(Path('/app/worker/model-hashes.json').read_text())
        for relative, expected in manifest.items():
            model = Path.home() / '.paddleocr' / relative
            if hashlib.sha256(model.read_bytes()).hexdigest() != expected:
                raise ValueError(f'Model integrity mismatch: {relative}')
    finally:
        inference.create_predictor = create_predictor
    log.info('models_initialized seconds=%.3f', monotonic() - start)
    return text, structure


def box(points, width, height):
    values = np.asarray(points).reshape(-1, 2)
    return [max(0, float(values[:, 0].min())), max(0, float(values[:, 1].min())),
            min(width, float(values[:, 0].max())), min(height, float(values[:, 1].max()))]


def page_result(image, number):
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
    for region in structure(image, return_ocr_result_in_table=True):
        if region['type'] == 'table':
            x1, y1, x2, y2 = region['bbox']
            refs = [t['id'] for t in tokens
                    if x1 <= (t['bbox'][0] + t['bbox'][2]) / 2 <= x2
                    and y1 <= (t['bbox'][1] + t['bbox'][3]) / 2 <= y2]
            cells = []
            for points, (content, confidence) in zip(region['res']['boxes'], region['res']['rec_res'], strict=True):
                a, b, c, d = points
                cells.append({'text': content, 'bbox': [a + x1, b + y1, c + x1, d + y1]})
            tables.append({'bbox': [x1, y1, x2, y2], 'html': region['res']['html'],
                           'token_ids': refs, 'cells': cells})
    return {'page': number, 'width': width, 'height': height, 'tokens': tokens, 'tables': tables}


def recognize(path: str) -> dict:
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
                    pages.append(page_result(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), number))
        else:
            with Image.open(source) as original:
                if original.width * original.height > 25_000_000:
                    raise ValueError('Image exceeds 25MP')
                rgb = np.asarray(ImageOps.exif_transpose(original).convert('RGB'))
                pages.append(page_result(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), 1))
        result = {'schema_version': 1, 'pages': pages}
        validate_ocr(result)
    log.info('ocr pages=%s seconds=%.3f', len(pages), monotonic() - start)
    return result
