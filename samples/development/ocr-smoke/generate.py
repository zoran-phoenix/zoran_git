"""Original synthetic inputs, no personal data or precomputed OCR answers."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import fitz

root = Path(__file__).parent
image = Image.new('RGB', (1400, 1800), 'white')
draw = ImageDraw.Draw(image)
font_path = '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc'
font = ImageFont.truetype(font_path, 42)
title = ImageFont.truetype(font_path, 58)
draw.text((100, 100), '商业发票 Commercial Invoice', font=title, fill='black')
draw.text((100, 230), 'Synthetic sample 2026-12-10', font=font, fill='black')
rows = [('商品编码 SKU', '数量 Qty', '金额 USD'), ('SKU-001', '12', '120.00'),
        ('SKU-002', '24', '240.00'), ('SKU-003', '36', '360.00'),
        ('SKU-004', '48', '480.00'), ('SKU-005', '60', '600.00')]
xs = [100, 650, 950, 1300]
ys = [400 + n * 95 for n in range(len(rows) + 1)]
for x in xs:
    draw.line((x, ys[0], x, ys[-1]), fill='black', width=3)
for y in ys:
    draw.line((xs[0], y, xs[-1], y), fill='black', width=3)
for n, row in enumerate(rows):
    for col, text in enumerate(row):
        draw.text((xs[col] + 24, ys[n] + 22), text, font=font, fill='black')
image.save(root / 'invoice.png')
image.save(root / 'invoice.jpg', quality=98)
exif = Image.Exif()
exif[274] = 6
image.transpose(Image.Transpose.ROTATE_90).save(root / 'rotated-exif.jpg', quality=98, exif=exif)
doc = fitz.open()
for number in (1, 2):
    page = doc.new_page(width=700, height=900)
    page.insert_image(page.rect, filename=str(root / 'invoice.png'))
    page.insert_text((50, 850), f'Page {number}', fontsize=16)
doc.save(root / 'two-pages.pdf')
