Python 3.11.18 Linux x86_64 CPU worker. API stays Python 3.14; applications share
PostgreSQL JSON and `contracts/job-v1.schema.json`, never application imports.

Real pipeline: PaddleOCR 2.9.1 / Paddle 2.6.2, PP-OCRv4 Chinese detection and
bilingual recognition, 180-degree text classifier, PPStructureV2 CDLA layout,
Chinese SLANet tables. Images use EXIF-normalized pixels; PDFs render at 144 DPI.
Coordinates refer to upright/rendered pixels. Arbitrary sideways scans without
orientation metadata are not auto-corrected.

Measured native compatibility: load OpenCV before Paddle; remove Paddle's
`self_attention_fuse_pass` during predictor creation (otherwise SIGSEGV / SIGILL
on the tested Intel Ultra CPU). No GPU/ONNX/cloud fallback. Dependencies freeze
in `uv.lock`; five models' 15 files verify against `model-hashes.json`.

Single process, single job. Task7 owner→shipment→job locking and
worker+attempt+stage fencing. Originals resolve only through matching Document
rows and internal 32-hex keys with size/hash verification. Structure/audit jobs
explicitly fail `model_unavailable`; completed OCR survives. No cloud calls.
No automatic failed/interrupted retry. DB loss/native crash leaves a lease
that expires after two minutes; next poll/API read records interrupted, then
the user may explicitly retry.

Genuine upstream table HTML may merge rows. `tables.cells` are actual table-crop
OCR regions, not reliable grid cells. Task11 must retain uncertainty/evidence.
