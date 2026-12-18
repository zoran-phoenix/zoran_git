"""Validate OCR wire values under both independent runtimes, no app imports."""
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError


def test_ocr_contract():
    schema = json.loads(Path(__file__).with_name('job-v1.schema.json').read_text())
    validator = Draft202012Validator({'$defs': schema['$defs'], '$ref': '#/$defs/ocr'})
    evidence = {'schema_version': 1, 'pages': [{'page': 1, 'width': 100, 'height': 100,
                'tokens': [{'id': 'p1-t1', 'text': '合同 Invoice', 'bbox': [1, 2, 80, 20]}],
                'tables': [{'bbox': [0, 0, 100, 100], 'html': '<table></table>',
                            'token_ids': ['p1-t1'], 'text_regions': [], 'cells': [{'text': '合同 Invoice', 'bbox': [1, 2, 80, 20]}]}]}]}
    validator.validate(json.loads(json.dumps(evidence)))
    invalid = copy.deepcopy(evidence)
    invalid['pages'][0]['tokens'][0]['bbox'] = [1, 2]
    try:
        validator.validate(invalid)
    except ValidationError:
        pass
    else:
        raise AssertionError('Malformed OCR coordinates accepted')


if __name__ == '__main__':
    test_ocr_contract()
    print('OCR v1 contract valid and malformed coordinates rejected')
