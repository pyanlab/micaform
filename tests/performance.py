"""Run in a separate process on the desktop with the QA mouse fixture."""
import statistics as st
from pathlib import Path
src=Path(__file__).with_name('qa').read_text()
exec(src[:src.index('w=Window();')])
clock=time.perf_counter
frames=[];snow=[];header=[];launch=[]
class Bench(Window):
 def paintEvent(self,e):
  start=clock()
  super().paintEvent(e)
  frames.append((start,1000*(clock()-start)))
  if e.rect().top()<60:header.append(start)
 def drawSnow(self,*a):
  t=clock();super().drawSnow(*a);snow.append((clock()-t)*1000)
class Intro(LaunchScreen):
 def paintEvent(self,e):
  t=clock();super().paintEvent(e);launch.append((t,1000*(clock()-t)))
def wait(ms):
 loop=QEventLoop();timer=QTimer();timer.setTimerType(Qt.TimerType.PreciseTimer);timer.timeout.connect(loop.quit);timer.start(ms);loop.exec()
def mem():
 return round(int(next(l for l in Path('/proc/self/status').read_text().splitlines() if l.startswith('VmRSS')).split()[1])/1024,1)
def stats(times):
 gaps=sorted((b-a)*1000 for a,b in zip(times,times[1:]))
 if not gaps:return {}
 return dict(p50=round(st.median(gaps),2),p95=round(gaps[int(.95*len(gaps))],2),worst=round(max(gaps),2),over50=sum(g>50 for g in gaps))
def trial(name,ms):
 frames.clear();snow.clear();header.clear()
 start=clock();cpu=time.process_time();wait(ms);wall=clock()-start
 print(name,json.dumps(dict(sec=round(wall,2),cpu=round(100*(time.process_time()-cpu)/wall,2),rss=mem(),fps=round(len(frames)/wall,2),paintMs=round(st.mean([d for _,d in frames] or [0]),3),snowMs=round(st.mean(snow or [0]),3),**stats([t for t,_ in frames]))),flush=True)
w=Bench();w.watch.stop();w.setWindowTitle('Micaform · Проверка плавности');w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating);w.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus);w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
w.conf.update(animate=True,menu_snow=False)

w.show();wait(500);assert w.device
w.led['colors']=['#A6DFFF']*3;w.base=deepcopy(w.data);w.rebuild()
print(q.platformName(),w.width(),w.height(),w.screen().refreshRate(),w.devicePixelRatioF(),flush=True)
def toggle(enabled):
 w.conf['menu_snow']=enabled;w.syncSnow();w.update();wait(450)
for i in ([False,True,True,False] if "--short" not in sys.argv else []):
 toggle(i);trial('snow' if i else 'off',4000)
toggle(True)
for i in (False,True):
 toggle(i);dur=[];gaps=[];counts=[];cost=[]
 for tab in [1,0,2]*4:
  header.clear();start=clock();w.setpage(0,tab);cost.append(1000*(clock()-start));wait(315)
  counts.append(len(header));dur.append((header[-1]-start)*1000)
  gaps.extend((b-a)*1000 for a,b in zip(header,header[1:]))
 print('nav',i,'frames',counts,'medianMs',round(st.median(dur),2),'p95Gap',round(sorted(gaps)[int(len(gaps)*.95)],2),'maxGap',round(max(gaps),2),'rebuildMs',round(st.mean(cost),2),flush=True)
w.showMaximized();wait(600);print('maximized',w.width(),w.height());trial('max',4000)
w.showNormal();wait(500)
s=Intro(w);wait(5100)
print('intro',len(launch),stats([t for t,_ in launch]),'avgPaintMs',round(st.mean(d for _,d in launch),2),flush=True)
assert not errors,errors
w.showMinimized();wait(650);print('minimized',w.isMinimized(),w.snowTimer.isActive());trial('min',3000)
w.hide()
