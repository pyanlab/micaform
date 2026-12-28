"""Offline smoke checks. No system bus, USB device or display is required."""
import ast
import json
from pathlib import Path
import sys
root=Path(__file__).resolve().parent/'usr'
app=root/'share/micaform'
sys.path.insert(0,str(app))
for fn in ('app.py','hardware.py','restore.py'):
    ast.parse((app/fn).read_text())
import hardware as hw
import restore
import app as gui
assert (root/'bin/micaform').is_file()
records=json.loads((app/'models.json').read_text())
assert len(records)==104
assert (app/'hat.svg').is_file()
for item in records:
    assert (app/item['file']).read_bytes()[:8]==b'\x89PNG\r\n\x1a\n'
    for pid in item['ids']+['ffff']:
        assert hw.photo_for(dict(name=item['name'],model='usb:046d:'+pid+':0'))==item
assert hw.photo_for(dict(name='G305',other=True,model='usb:1234:4074:0')) is None
assert not restore.pending({})
assert len(hw.BINDINGS)==len(hw.KEYS)
led=dict(hw.RGB,sync=False,colors=['#AE1132','#123456','#FA00BB'])
assert hw.static_colors(led)==[bytes.fromhex(c[1:]) for c in led['colors']]
print('Micaform: application, 104 catalog entries, bindings and RGB checks passed')
