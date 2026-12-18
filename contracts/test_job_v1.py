"""Run with Python 3.11/3.14 + jsonschema; deliberately imports no API source."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker


def main():
    schema = json.loads(Path(__file__).with_name('job-v1.schema.json').read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    payload = {'amount': str(Decimal('1.20')), 'at': datetime.now(timezone.utc).isoformat(), 'document_id': str(uuid4())}
    wire = {'schema_version': 1, 'job_id': str(uuid4()), 'owner_id': str(uuid4()), 'shipment_id': str(uuid4()), 'input_versions': {'shipment': 1}, 'stage': 'ocr', 'payload': payload}
    validator.validate(json.loads(json.dumps(wire)))
    for patch in ({'schema_version': 2}, {'job_id': 'not-a-uuid'}, {'stage': 'fake_success'}, {'input_versions': {'shipment': '1'}}, {'internal_path': '/uploads/private'}):
        assert list(validator.iter_errors({**wire, **patch})), patch
    assert all(isinstance(v, str) for v in wire['payload'].values())
    print('job-v1 JSON Schema: valid wire and 5 invalid cases verified; no application imports')


if __name__ == '__main__':
    main()
