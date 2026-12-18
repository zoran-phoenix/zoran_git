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
in `uv.lock`; each model's files verify against `model-hashes.json` after
upstream download and before its native predictor loads.

Single process, single job. Task7 owner→shipment→job locking and
worker+attempt+stage fencing. Originals resolve only through matching Document
rows and internal 32-hex keys with size/hash verification. Structure/audit jobs
explicitly fail `model_unavailable`; completed OCR survives. No cloud calls.
No automatic failed/interrupted retry. DB loss/native crash leaves a lease
that expires after two minutes; next poll/API read records interrupted, then
the user may explicitly retry. The resident process catches database errors only
at its polling boundary and reconnects on the next poll; it never replays the
uncertain job.

Genuine upstream `html` is retained and may merge rows. `tables.cells` contain
regions enclosed by actual ruled borders, extracted with OpenCV directional
morphology and contour hierarchy; OCR tokens within each cell supply its text
(including empty cells). Unruled/open grids yield no recovered cells.
`text_regions` retains table-crop OCR fragments separately. Reference:
https://github.com/opencv/opencv/blob/4.11.0/samples/python/tutorial_code/imgProc/morph_lines_detection/morph_lines_detection.py
This limited ruled-grid recovery is not a business accuracy guarantee.
