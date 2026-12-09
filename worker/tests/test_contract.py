import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, FormatChecker, ValidationError


def test_shared_job_contract():
    from app.contract import validate_ocr

    schema = json.loads(Path('/app/contracts/job-v1.schema.json').read_text())
    Draft202012Validator.check_schema(schema)
    wire = dict(schema_version=1, job_id=str(uuid4()), owner_id=str(uuid4()),
                shipment_id=str(uuid4()), input_versions={'shipment': 1}, stage='ocr', payload={})
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(json.loads(json.dumps(wire)))
    result = {'schema_version': 1, 'pages': [{'page': 1, 'width': 100, 'height': 100,
               'tokens': [{'id': 'p1-t1', 'text': '商业发票', 'bbox': [1, 2, 90, 30]}], 'tables': []}]}
    validate_ocr(result)
    for patch in ({'schema_version': 2}, {'pages': []}):
        with pytest.raises(ValidationError):
            validate_ocr({**result, **patch})
    for patch in ({'text': None}, {'bbox': [1, 2]}, {'id': ''}):
        invalid = copy.deepcopy(result)
        invalid['pages'][0]['tokens'][0].update(patch)
        with pytest.raises(ValidationError):
            validate_ocr(invalid)
    for patch in ({'schema_version': 2}, {'job_id': '../file'}, {'stage': 'done'}):
        with pytest.raises(ValidationError):
            validator.validate({**wire, **patch})
