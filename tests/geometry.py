"""Measure opaque product bounds for the desktop preview, retaining original images."""
from pathlib import Path
import json
from PySide6.QtGui import QImage
root=Path(__file__).resolve().parents[1]/'source'
db=root/'models.json'
models=json.loads(db.read_text())
lookup=bytes(int(v>=88) for v in range(256))
for row in models:
    image=QImage(str(root/row['file'])).convertToFormat(QImage.Format.Format_RGBA8888)
    width=image.width()
    alpha=bytes(image.constBits())[3::4].translate(lookup)
    # The M750 product page also has a separate award badge on the far left.
    start=300 if row['file'].endswith('/m750-signature-wireless-mouse.png') else 0
    bounds=[]
    for y in range(image.height()):
        scan=alpha[y*width:(y+1)*width]
        x=scan.find(b'\x01',start)
        if x>=0:bounds.append((x,scan.rfind(b'\x01'),y))
    left=min(b[0] for b in bounds);right=max(b[1] for b in bounds)
    top=bounds[0][2];bottom=bounds[-1][2]
    assert right-left>90 and bottom-top>90
    row['bounds']=[left,top,right+1-left,bottom+1-top]
db.write_text(json.dumps(models,ensure_ascii=False,indent=2)+'\n')
