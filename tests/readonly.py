"""Launch against a real mouse using only reads. Fail on any attempted mutation."""
import os,sys,time,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
real=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'nexus-mouse/config.json'
temp=tempfile.TemporaryDirectory()
os.environ.update(QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=temp.name)
sys.path.insert(0,sys.argv[1] if len(sys.argv)>1 else 'source')
from app import *
from copy import deepcopy
original=real.read_bytes()
FILE.parent.mkdir()
FILE.write_bytes(original)
def prohibited(*args,**kwargs):raise AssertionError('Hardware write attempted')
for name in ['apply','save_driver']:setattr(hw,name,prohibited)
for name in ['write_sector','light','set_sensor','commit_profile']:setattr(hw.Link,name,prohibited)
q=QApplication([])
q.setStyle('Fusion')
errors=[]
w=Window()
w.watch.stop()
w.alert=lambda e:errors.append(str(e))
w.show()
def wait():
 for i in range(500):
  q.processEvents()
  if i>15 and not w.busy:return
  time.sleep(.01)
 raise TimeoutError('device did not respond')
wait()
assert not errors and w.device and w.cap['direct'],errors
w.conf['animate']=False
start=deepcopy(w.base)
print('Read',w.title(w.device),start['dpi'],start['hz'],len(start['buttons']),start['steps'])
for tab in [0,1]:
 w.setpage(0,tab);wait();assert not w.grab().isNull()
w.inspect_device();wait()
print('Firmware',w.fw)
for page in (2,1):w.setpage(page);wait();assert not w.grab().isNull()
assert w.base==start and not w.diff()
for profile in w.profiles.values():pf.check(profile,w.cap,w.base)
shared=pf.pack('Проверка',w.device,w.cap,w.base,w.data)
assert pf.unpack(shared,w.device,w.cap,w.base)[1]['buttons']==w.base['buttons']
assert real.read_bytes()==original and not errors
print('Existing profiles loaded',len(w.profiles),'read only OK')
q.aboutToQuit.connect(w.deleteLater)
QTimer.singleShot(50,w.close)
sys.exit(q.exec())
