from pathlib import Path
src=Path(__file__).with_name('qa').read_text()
exec(src[:src.index('w=Window();')])
w=Window();w.watch.stop()
w.scan=lambda *a,**kw:None
w.conf['animate']=False
w.resize(1200,800)
for row in json.loads((HERE/'models.json').read_text()):
 dev=dict(d1,name=row['name'],photo=row)
 w.device=dev;w.devs=[dev];w.label='Тест';w.profiles={}
 w.cap,w.data=raw(dev);w.base=deepcopy(w.data)
 w.rebuild();assert not w.grab().isNull()
 assert not w.productCache[row['file']].isNull()
 QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
assert not errors,errors
print('104 device previews rendered OK')
