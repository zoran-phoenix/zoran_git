"""Offline model-selection preflight. Intentionally has no paid execution mode yet."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def blocked_report():
    manifest = json.loads((ROOT / 'eval/manifest.json').read_text(encoding='utf-8'))
    development = ROOT / 'samples/development/manifest.json'
    if hashlib.sha256(development.read_bytes()).hexdigest() != manifest['sets']['development']['manifest_sha256']:
        raise ValueError('Frozen development manifest changed')
    return {
        'status': 'BLOCKED', 'winner': None, 'real_model_calls': 0, 'metrics': None,
        'development_files': manifest['sets']['development']['files'],
        'manifest_sha256': manifest['sets']['development']['manifest_sha256'],
        'candidates': {'qwen': {'model': None, 'price': None}, 'deepseek': {'model': None, 'price': None}},
        'reasons': [
            'No explicit paid evaluation authorization; never use Codex credentials.',
            'DeepSeek key missing; Windows user DASHSCOPE_API_KEY existence is not container configuration.',
            'Current non-reasoning candidate versions, structured output/tools support and official CNY prices/date unverified.',
            'No real baseline, tool safety run, cost, latency, tokens or accuracy evidence.',
            'Live evaluation runner is not delivered: add job-bound candidate authorization to the Task10 gateway before any paid evaluation.',
        ],
        'required_protocol': [
            'Freeze identical development inputs, OCR indexes, prompts, field schema and tool safety cases for both candidates; run one baseline each.',
            'Every request including evaluation must reserve atomically through Task10 and retain unknown usage without replay.',
            'Record model/version, official endpoint, official CNY price source/date, usage receipts, document cost and latency.',
            'Score automatic fields >=95%, valid structured tool parameters and zero unauthorized actions; no eligible candidate means BLOCKED.',
            'Choose eligible measured lower total cost, tie-break latency, then enable exactly one production provider.',
        ],
        'test_doubles': 'Boundary tests only; never real quality, cost or selection evidence.',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(blocked_report(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
