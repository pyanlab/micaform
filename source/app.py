#!/usr/bin/python3
import i18n
from i18n import tr
import threading,math,sys,os,json,time,traceback,subprocess
from pathlib import Path
from copy import deepcopy
# Use distribution Qt bindings. Older Ubuntu releases provide PyQt6.
try:
    from PySide6.QtCore import *
    from PySide6.QtGui import *
    from PySide6.QtWidgets import *
    from PySide6.QtDBus import QDBusConnection,QDBusMessage
except ImportError:
    from PyQt6.QtCore import *
    from PyQt6.QtCore import pyqtSignal as Signal, pyqtSlot as Slot
    from PyQt6.QtGui import *
    from PyQt6.QtWidgets import *
    from PyQt6.QtDBus import QDBusConnection,QDBusMessage
import hardware as hw
import profiles as pf

HERE=Path(__file__).resolve().parent
CONF=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))
FILE=CONF/'nexus-mouse'/'config.json'
SERVICE='nexus-mouse-rgb.service'
A='#BED4EE'; FG='#F3F6FB'; MUT='#AAAFB9'; GREEN='#54D89A'
BUTTON_POINTS=[(-73,389,-171,389),(73,389,171,389),(0,362,-35,201),(-163,576,-220,576),(-163,482,-220,482),(0,468,94,468)]
SWATCHES=(('#FF0000',tr('Красный')),('#FF9B1A',tr('Оранжевый')),('#00FF00',tr('Зелёный')),('#0000FF',tr('Синий')),('#9900FF',tr('Фиолетовый')),('#FFFFFF',tr('Белый')))
ROUTES={'auto':tr('Авто · с проверкой RGB'),'echo':tr('По цветам с проверкой'),'ranges':tr('По диапазонам'),'legacy':tr('Одним пакетом'),'single':tr('По одной зоне')}
BTN=[tr('Левая кнопка'),tr('Правая кнопка'),tr('Колесо'),tr('Боковая • назад'),tr('Боковая • вперёд'),tr('Кнопка DPI')]
def connection(dev):
    if dev['model'].lower().startswith('bluetooth:'):return 'Bluetooth'
    if 'receiver' in dev['name'].lower() or dev['model'].lower().startswith('usb:046d:4'):return tr('USB-приёмник')
    return 'USB'

def devices_now():
    return {str(x.resolve()) for x in [*hw.SYS.glob('hidraw*'),*Path('/sys/class/input').glob('event*')]}

def readconfig():
    for path in (FILE,FILE.with_suffix('.bak')):
        try:
            x=json.loads(path.read_text())
            if isinstance(x,dict):return x
        except (OSError,ValueError,RecursionError):pass
    return {}

def atomic_write(path,blob):
    file=QSaveFile(str(path))
    if not file.open(QIODevice.OpenModeFlag.WriteOnly) or file.write(blob)!=len(blob) or not file.commit():
        raise IOError(file.errorString())

def persist(c):
    FILE.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    data=json.dumps(c,ensure_ascii=False,indent=2).encode()
    if FILE.exists():
        previous=FILE.read_bytes()
        if previous==data:return
        try:valid=isinstance(json.loads(previous),dict)
        except (ValueError,RecursionError):valid=False
        if valid:atomic_write(FILE.with_suffix('.bak'),previous)
    atomic_write(FILE,data)

def background_on():
    return subprocess.run(['systemctl','--user','is-enabled','--quiet',SERVICE],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=4).returncode==0

def background_set(on):
    action='enable' if on else 'disable'
    r=subprocess.run(['systemctl','--user',action,'--now',SERVICE],capture_output=True,text=True,timeout=12)
    if r.returncode:raise RuntimeError(r.stderr or tr('Не удалось изменить автозапуск'))

def font(px,bold=500,italic=False):
    if not hasattr(font,'family'):
        ids=[QFontDatabase.addApplicationFont(str(file)) for file in sorted(HERE.glob('Onest-*.ttf'))]
        index=ids[0] if ids else -1
        font.family=(QFontDatabase.applicationFontFamilies(index) or ['Onest'])[0]
    f=QFont(font.family)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    f.setPixelSize(max(10,round(px)));f.setWeight(QFont.Weight(bold));f.setItalic(italic)
    return f
def rect(x,y,w,h):return QRectF(float(x),float(y),float(w),float(h))
def color(c):return QColor(c)
def pen(c,w):return QPen(QColor(c),w,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin)
def txt(p,r,t,size=21,weight=500,c=FG,align=Qt.AlignmentFlag.AlignLeft,italic=False):
    f=font(size,weight,italic)
    fm=QFontMetricsF(f)
    if fm.horizontalAdvance(t)>r.width():
        f.setPixelSize(max(15,int(size*r.width()/fm.horizontalAdvance(t))))
        t=QFontMetricsF(f).elidedText(t,Qt.TextElideMode.ElideRight,r.width())
    p.setFont(f);p.setPen(QColor(c));p.drawText(r,align|Qt.AlignmentFlag.AlignVCenter,t)
def grad(x,y,u,v,*cs):
    g=QLinearGradient(x,y,u,v)
    for i,c in enumerate(cs):g.setColorAt(i/(len(cs)-1),QColor(c))
    return g
def box(p,r,bg,stroke=None,radius=7):
    p.setPen(pen(stroke,1.3) if stroke else Qt.PenStyle.NoPen)
    p.setBrush(QBrush(bg) if not isinstance(bg,str) else QColor(bg))
    if radius<8 or 2*radius>=min(r.width(),r.height()):
        p.drawRoundedRect(r,radius,radius)
        return
    # Slightly longer shoulders than a quarter circle.
    a=min(1.34*radius,r.width()/2,r.height()/2)
    x,y,X,Y=r.left(),r.top(),r.right(),r.bottom()
    b=a*.33
    path=QPainterPath(QPointF(x+a,y))
    path.lineTo(X-a,y);path.cubicTo(X-b,y,X,y+b,X,y+a)
    path.lineTo(X,Y-a);path.cubicTo(X,Y-b,X-b,Y,X-a,Y)
    path.lineTo(x+a,Y);path.cubicTo(x+b,Y,x,Y-b,x,Y-a)
    path.lineTo(x,y+a);path.cubicTo(x,y+b,x+b,y,x+a,y)
    path.closeSubpath();p.drawPath(path)

def winterMark(p):
    if not hasattr(winterMark,'pix'):
        winterMark.pix=QPixmap(str(HERE/'hat.svg'))
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(106,29);p.rotate(-7);p.translate(-106,-29)
    p.drawPixmap(rect(87,2,58,39.55),winterMark.pix,QRectF(winterMark.pix.rect()))
    p.restore()
def polygon(p,points,fill,outline=None):
    p.setBrush(QBrush(fill) if not isinstance(fill,str) else QColor(fill));p.setPen(pen(outline,1.2) if outline else Qt.PenStyle.NoPen)
    p.drawPolygon(QPolygonF([QPointF(*v) for v in points]))
def circle(p,x,y,r,c,edge=None,width=2):
    p.setBrush(QColor(c));p.setPen(pen(edge,width) if edge else Qt.PenStyle.NoPen);p.drawEllipse(QPointF(x,y),r,r)
def line(p,x,y,X,Y,c=FG,w=1.6):
    p.setPen(pen(c,w));p.drawLine(QPointF(x,y),QPointF(X,Y))
def chevron(p,x,y,c=MUT):
    line(p,x-5,y-2,x,y+3,c,2.1);line(p,x,y+3,x+5,y-2,c,2.1)

def glyph(p,k,x,y,c=FG,size=1):
    p.save();p.translate(x,y);p.scale(size,size)
    p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(pen(c,2.15))
    def stroke(a,b,d,e):line(p,a,b,d,e,c,2.15)
    if k=='mouse':
        p.drawRoundedRect(rect(-12,-17,24,34),12,12)
        stroke(0,-10,0,-4)
    elif k=='profiles':
        for i in [3,9]:
            stroke(-13,i-2,0,i+4);stroke(0,i+4,13,i-2)
        polygon(p,[(-14,-5),(0,-12),(14,-5),(0,1)],'transparent',c)
    elif k=='settings':
        path=QPainterPath()
        for i in range(8):
            for d,r in [(-.5,11),(-.32,11),(-.21,14),(.21,14),(.32,11)]:
                a=(i+d)*math.pi/4
                pt=QPointF(math.cos(a)*r,math.sin(a)*r)
                if path.isEmpty() and i==0 and d==-.5:path.moveTo(pt)
                else:path.lineTo(pt)
        path.closeSubpath();p.drawPath(path);p.drawEllipse(QPointF(0,0),4.4,4.4)
    elif k=='refresh':
        p.drawArc(rect(-10,-10,20,20),46*16,291*16);stroke(7,-14,7,-6);stroke(0,-6,7,-6)
    elif k=='display':
        p.drawRoundedRect(rect(-13,-10,26,17),2.5,2.5)
        stroke(-5,12,5,12);stroke(0,8,0,11)
    elif k=='light':
        p.drawEllipse(QPointF(0,0),6.3,6.3)
        for _ in range(8):
            stroke(0,11,0,15);p.rotate(45)
    elif k=='assign':
        p.drawRoundedRect(rect(-12,-12,24,24),4,4)
        stroke(-5,0,5,0);stroke(0,-5,0,5)
    elif k=='dpi':
        p.drawEllipse(QPointF(0,0),11,11)
        for _ in range(4):stroke(0,7,0,15);p.rotate(90)
        circle(p,0,0,2.5,c)
    elif k=='hz':
        for a,b,d,e in [(-14,1,-7,1),(-7,1,-3,-9),(-3,-9,3,10),(3,10,7,1),(7,1,14,1)]:stroke(a,b,d,e)
    elif k=='back':
        stroke(-11,0,11,0);stroke(-11,0,-3,8);stroke(-11,0,-3,-8)
    p.restore()

class Task(QThread):
    done=Signal(object,object)
    def __init__(self,fun,parent):super().__init__(parent);self.fun=fun
    def run(self):
        try:self.done.emit(self.fun(),None)
        except Exception as e:
            traceback.print_exc()
            self.done.emit(None,str(e))

def frameMs(widget,limit=144):
    rate=widget.screen().refreshRate() or 60
    return max(7,round(1000/min(limit,max(30,rate))))

class FrameTimer(QTimer):
    def __init__(self,animation):
        super().__init__(animation)
        self.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock=QElapsedTimer()
        self.timeout.connect(self.step)
    @Slot()
    def step(self):
        motion=self.parent()
        if motion.state()!=QAbstractAnimation.State.Paused:
            self.stop();return
        elapsed=min(self.clock.elapsed(),motion.duration())
        if elapsed>=motion.duration():self.stop()
        motion.setCurrentTime(elapsed)

def play(animation,owner):
    animation.start()
    # Use Qt's native animation driver on older PyQt distributions.
    if qVersion().split('.')[0]=='6' and int(qVersion().split('.')[1])<6:return
    animation.pause()
    if not hasattr(animation,'ticker'):animation.ticker=FrameTimer(animation)
    animation.ticker.clock.start()
    animation.ticker.start(frameMs(owner))

def grain(p,bounds):
    # Immutable fine monochrome grain. Never regenerate it during motion.
    if not hasattr(grain,'tile'):
        import random
        rng=random.Random(274)
        raw=bytes(rng.randrange(9) for _ in range(192*192))
        tile=QImage(raw,192,192,192,QImage.Format.Format_Indexed8)
        tile.setColorTable([qRgba(255,255,255,i) for i in range(9)])
        grain.tile=QPixmap.fromImage(tile)
    p.drawTiledPixmap(QRectF(bounds),grain.tile)

def glide(parent,start,end,callback,duration=210):
    motion=QVariantAnimation(parent)
    motion.setDuration(duration)
    motion.setEasingCurve(QEasingCurve.Type.OutCubic)
    motion.setStartValue(float(start));motion.setEndValue(float(end))
    motion.valueChanged.connect(callback)
    play(motion,parent)
    return motion

class Btn(QAbstractButton):
    def __init__(self,parent,style,title,fn,active=False,extra=None):
        super().__init__(parent);self.style=style;self.active=active;self.extra=extra;self.setText(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(lambda:fn())
        self.heat=0.
        self.progress=float(active)
        if style=='switch' and parent.conf.get('animate',True):
            self.progress=parent.switchHistory.get(title,float(active))
            if self.progress!=float(active):
                self.travel=glide(self,self.progress,active,self.moveThumb,190)
        self.fade=QVariantAnimation(self);self.fade.setDuration(145)
        self.fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fade.valueChanged.connect(self.warm)
    def moveThumb(self,v):
        self.progress=v;self.update()
    def warm(self,v):
        self.heat=v;self.update()
    def transition(self,to):
        if not self.window().conf.get('animate',True):self.warm(to);return
        self.fade.stop();self.fade.setStartValue(self.heat);self.fade.setEndValue(to);play(self.fade,self)
    def enterEvent(self,e):
        self.transition(1.)
        if getattr(self.window(),'tab',None)==1:self.window().update()
    def leaveEvent(self,e):
        self.transition(0.)
        if getattr(self.window(),'tab',None)==1:self.window().update()
    def paintEvent(self,e):
        host=self.window();s=host.s;p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.TextAntialiasing)
        p.scale(s,s);w,h=self.width()/s,self.height()/s
        k,t,sel=self.style,self.text(),self.active
        hot=self.underMouse() and self.isEnabled()
        if not self.isEnabled():p.setOpacity(.48)
        r=rect(1,1,w-2,h-2)
        def tint(start,end,amount=None):
            return QColor(*(round(a+(b-a)*(self.heat if amount is None else amount)) for a,b in zip(QColor(start).getRgb(),QColor(end).getRgb())))
        bg=tint('#23262D','#303135')
        if self.isDown():bg='#41484F'
        ac='#56B7EF' if self.isDown() else tint(A,'#A5E5FF')
        if k=='nav':
            ink=A if sel else tint(MUT,FG)
            txt(p,r,t,19,600,ink,Qt.AlignmentFlag.AlignCenter)
        elif k=='icon':
            if sel or self.heat:box(p,r,'#232A31' if sel else bg,None,15)
            glyph(p,self.extra,w/2,h/2,A if sel else (FG if hot else MUT),.86)
        elif k=='device':
            if hot:box(p,r,'#22272C',None,9)
            title=host.title(host.device)
            tw=QFontMetricsF(font(32,700)).horizontalAdvance(title)
            txt(p,rect(14,4,w-56,49),title,32,700)
            circle(p,20,71,5,GREEN)
            txt(p,rect(36,54,w-44,32),tr('Подключено  ·  ')+connection(host.device),17,500,MUT)
            chevron(p,min(w-20,39+tw),29)
        elif k=='profile':
            if hot:box(p,r,'#252A30',None,14)

            txt(p,rect(8,0,w-56,h),t,18,500,FG,Qt.AlignmentFlag.AlignRight)
            chevron(p,w-17,h/2)
        elif k=='stats':
            if hot:box(p,r,'#191A1E',None,9)
            d=host.data
            if d:
                glyph(p,'dpi',32,h/2,A if hot else MUT,.78)
                txt(p,rect(55,0,112,h),str(d['dpi'])+' DPI',18,500,FG if hot else MUT)
                line(p,173,h/2-10,173,h/2+10,'#444950',1.2)
                glyph(p,'hz',208,h/2,A if hot else MUT,.8)
                txt(p,rect(232,0,102,h),str(d['hz'])+tr(' Гц'),18,500,FG if hot else MUT)
        elif k=='switch':
            v=self.progress
            box(p,r,tint('#414349',ac,v),None,h/2)
            circle(p,h/2+(w-h)*v,h/2,h/2-5,tint('#E9ECF0','#132129',v))
        elif k=='chip':
            if sel:
                box(p,r,self.extra,'#888E96' if hot else '#63696F',14)
            else:
                radius=min(w,h)/2-6
                if hot:circle(p,w/2,h/2,radius+2,'transparent',FG,1.5)
                circle(p,w/2,h/2,radius,self.extra)
        elif k=='apply':
            box(p,r,ac,None,17);txt(p,r,t,19,700,'#081921',Qt.AlignmentFlag.AlignCenter)
        elif k=='link':
            if hot:box(p,r,bg,None,13)
            txt(p,r,t,18,500,FG if hot else MUT,Qt.AlignmentFlag.AlignCenter)
        elif k=='zone':
            if hot and not sel:box(p,r,'#362F4050',None,12)
            if self.extra>=0 and host.led:
                circle(p,13,h/2,5.5,host.led['colors'][self.extra],'#87929C',.85)
                r.adjust(15,0,-1,0)
            txt(p,r,t,18,600 if sel else 500,A if sel else (FG if hot else MUT),Qt.AlignmentFlag.AlignCenter)
        elif k=='stage':
            box(p,r,bg,'#475868' if hot else '#31353C',13)
            txt(p,r,t,17,500,FG if t!=tr('Выкл.') else MUT,Qt.AlignmentFlag.AlignCenter)
        elif k=='choice':
            box(p,r,bg,'#525C69' if hot else '#31353C',15)
            txt(p,rect(17,0,w-50,h),t,19,500)
            chevron(p,w-20,h/2,FG if hot else MUT)
        else:
            box(p,r,'#203E49' if sel else bg,A if sel else '#353B44',14)
            txt(p,rect(9,0,w-18,h),t,19,600 if sel else 500,A if sel else FG,Qt.AlignmentFlag.AlignCenter)
        if self.hasFocus() and host.keyboard:box(p,rect(2,2,w-4,h-4),'transparent',A,11)
        p.end()

class Picker(QWidget):
    def __init__(self,parent,hue=False):
        super().__init__(parent);self.hue=hue;self.setCursor(Qt.CursorShape.CrossCursor);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr('Оттенок') if hue else tr('Насыщенность и яркость'))
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d=self.window();s=d.s;w=self.width();h=self.height()
        H,S,V=d.hsv
        pad=10*s+1
        if self.hue:
            g=QLinearGradient(pad,0,w-pad,0)
            for i in range(7):g.setColorAt(i/6,QColor.fromHsvF(i/6,1,1))
            box(p,rect(1,h*.35,w-2,h*.30),g,None,h*.25);x=H*(w-2*pad)+pad;y=h*.5
        else:
            r=rect(1,1,w-2,h-2);box(p,r,grad(pad,0,w-pad,0,'white',QColor.fromHsvF(H,1,1)),None,15*s)
            box(p,r,grad(0,pad,0,h-pad,'#00000000','black'),None,15*s);x=S*(w-2*pad)+pad;y=(1-V)*(h-2*pad)+pad
        radius=10*s
        x=max(radius+1,min(w-radius-1,x));y=max(radius+1,min(h-radius-1,y))
        circle(p,x,y+1,radius+2,'#58000000')
        circle(p,x,y,radius,QColor.fromHsvF(H,1 if self.hue else S,1 if self.hue else V),'white',2.5*s)
        if self.hasFocus() and d.keyboard:box(p,rect(1,1,w-2,h-2),'transparent',A)
        p.end()
    def mousePressEvent(self,e):self.mouseMoveEvent(e)
    def mouseMoveEvent(self,e):
        if not e.buttons()&Qt.MouseButton.LeftButton:return
        pad=10*self.window().s+1
        x=max(0,min(1,(e.position().x()-pad)/max(1,self.width()-2*pad)))
        y=max(0,min(1,(e.position().y()-pad)/max(1,self.height()-2*pad)))
        h,s,v=self.window().hsv;self.window().setHSV((x,s or 1,v or 1) if self.hue else (h,x,1-y))
    def keyPressEvent(self,e):
        h,s,v=self.window().hsv
        dx={Qt.Key.Key_Right:.01,Qt.Key.Key_Left:-.01}.get(e.key(),0);dy={Qt.Key.Key_Up:.01,Qt.Key.Key_Down:-.01}.get(e.key(),0)
        if dx or dy:self.window().setHSV(((h+dx+dy)%1,s,v) if self.hue else (h,max(0,min(1,s+dx)),max(0,min(1,v+dy))))
        else:super().keyPressEvent(e)

class Bar(QSlider):
    def __init__(self,parent,maxval,val,callback):
        super().__init__(Qt.Orientation.Horizontal,parent);self.setRange(0,maxval);self.setValue(val);self.valueChanged.connect(callback)
        self.setCursor(Qt.CursorShape.PointingHandCursor);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);s=self.window().s
        w=self.width();h=self.height()/2;r=9*s;u=r+2+(w-2*r-4)*self.value()/max(1,self.maximum())
        box(p,rect(1,h-2*s,w-2,4*s),'#474D54',None,5*s)
        box(p,rect(1,h-2*s,u,4*s),A,None,5*s)
        circle(p,u,h,r,FG if self.underMouse() else A,'#101923',1*s)
        if self.hasFocus() and self.window().keyboard:box(p,rect(1,1,w-2,2*h-2),'transparent',A)
    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self.mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:self.setSliderDown(False)
    def mouseMoveEvent(self,e):
        if e.buttons()&Qt.MouseButton.LeftButton:
            a=10*self.window().s+2
            self.setValue(round(self.maximum()*(e.position().x()-a)/(self.width()-2*a)))
    def wheelEvent(self,e):
        if self.hasFocus():super().wheelEvent(e)
        else:e.ignore()

class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Micaform')
        self.setWindowIcon(QIcon(str(HERE/'micaform.svg')))
        self.setMinimumSize(900,600)
        screen=QGuiApplication.primaryScreen().availableGeometry()
        a=min(.88,screen.width()*.92/1536,screen.height()*.89/1024)
        self.resize(round(1536*a),round(1024*a))
        self.testMask=self.testStop=None
        self.drafts={};self.previousZones=None
        self.mouseCache=None
        self.mouse=QPixmap(str(HERE/'mouse.png'))
        self.productCache={}
        self.conf=readconfig();self.tab=2;self.page=0;self.zone=0;self.offset=0
        self.device=None;self.devs=[];self.cap={};self.data={};self.base={};self.prefs={}
        self.widgets=[];self.texts=[];self.busy=False;self.error='';self.status='';self.keyboard=False
        self.notice=QTimer(self);self.notice.setSingleShot(True);self.notice.timeout.connect(lambda:self.message(''))
        self.watch=QTimer(self);self.watch.timeout.connect(self.monitor);self.watch.start(2300)
        self.anim=QTimer(self);self.anim.setTimerType(Qt.TimerType.PreciseTimer);self.anim.timeout.connect(self.repaintMouse)
        self.history=set();self.tick=0
        self.snowTimer=QTimer(self)
        self.snowTimer.setInterval(33)
        self.observedScreen=None
        self.previewCache=None
        self.snowTimer.setTimerType(Qt.TimerType.PreciseTimer)
        self.snowTimer.timeout.connect(self.advanceSnow)
        self.snowClock=QElapsedTimer()
        self.snowClock.start()
        self.snowSprites=LaunchScreen.make_snow()[::2]
        self.markers={}
        self.motion={}
        self.switchHistory={}
        self.setMouseTracking(True)
        self.rebuild()
        QTimer.singleShot(0,self.scan)
    def run(self,func,success,fail=None):
        if self.busy:return
        self.busy=True;self.update()
        def complete(result,err):
            self.busy=False;self.update()
            if err is not None:
                if fail:fail(err)
                else:self.alert(err)
            else:success(result)
        self.task=Task(func,self)
        self.task.done.connect(complete,Qt.ConnectionType.QueuedConnection)
        self.task.finished.connect(self.task.deleteLater)
        self.task.start()
    def prompt(self,title,msg):
        return QMessageBox.question(self,title,msg,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)==QMessageBox.StandardButton.Yes
    def alert(self,e):
        QMessageBox.warning(self,'Micaform',str(e)[:800])
    def save(self):
        try:
            persist(self.conf)
            return True
        except Exception as e:
            self.alert(tr('Не удалось сохранить настройки на компьютере. ')+str(e))
            return False
    def message(self,msg):
        self.status=msg
        if msg:self.notice.start(3200)
        self.update()
    def monitor(self):
        if self.busy or getattr(self,'polling',False) or QApplication.mouseButtons() or QApplication.activeModalWidget() or QApplication.activePopupWidget():return
        self.tick+=1
        paths=devices_now()
        if paths!=self.history or (not self.device and not self.tick%3):
            self.history=paths
            self.scan(quiet=True)
            return
        d=self.device
        devices=self.tick%12==0
        if not devices and (not d or not self.cap.get('direct') or not self.isVisible() or self.isMinimized()):return
        def poll():
            if devices:return hw.discover()[0]
            with hw.link(d) as h:return h.sensor()
        def checked(value,error):
            self.polling=False
            if self.busy or d is not self.device or QApplication.activeModalWidget() or QApplication.activePopupWidget():return
            if error or devices:
                if error or value!=self.devs:self.scan(quiet=True)
                return
            if value!=self.base['dpi'] and self.data['dpi']==self.base['dpi'] and (self.dbar is None or not self.dbar.isSliderDown() and not self.dedit.hasFocus()):
                self.base['dpi']=self.data['dpi']=value
                if self.dbar is not None:self.rebuild()
                else:self.update()
        self.polling=True
        job=Task(poll,self)
        job.done.connect(checked,Qt.ConnectionType.QueuedConnection)
        job.finished.connect(job.deleteLater)
        job.start()
    def scan(self,which=None,quiet=False):
        if self.busy:return
        prior=self.device
        target=which or (prior or {}).get('id') or self.conf.get('selected')
        self.seen=self.history=devices_now()
        if not quiet:self.message(tr('Поиск устройств…'))
        def work():
            ds,err=hw.discover()
            if not ds:return ds,None,None,err
            d=next((x for x in ds if x['id']==target),ds[0])
            cap,data=hw.read(d)
            return ds,d,(cap,data),err
        def done(result):
            ds,d,state,err=result
            self.message('');self.devs=ds
            if not d:self.disconnected(err);return
            if prior and prior['id']!=d['id'] and quiet:self.remember()
            same=prior and d['id']==prior['id']
            if quiet and same and d==prior and self.cap==state[0] and all(
                    self.base[k]==state[1][k] for k in self.base if k!='led' or not self.cap['direct']):
                return
            previous_label=self.label if same and quiet else None
            old=self.data;changes=self.diff() if same and quiet else set()
            self.device=d;self.cap,self.base=state;self.error=''
            if self.page==5:self.page=2
            self.previousZones=None
            if not isinstance(self.conf.get(d['id']),dict):self.conf[d['id']]={}
            self.prefs=self.conf[d['id']]
            if not isinstance(self.prefs.get('profiles'),dict):self.prefs['profiles']={}
            if not isinstance(self.prefs.get('name'),str):self.prefs.pop('name',None)
            self.conf['selected']=d['id']
            self.profiles=self.prefs.setdefault('profiles',{})
            self.label=previous_label or self.prefs.get('name',tr('Рабочий стол'))
            if self.cap['direct']:
                if self.prefs.get('applied_rgb'):
                    try:
                        hw.check_led(self.prefs['applied_rgb'],self.cap)
                        self.base['led']=deepcopy(self.prefs['applied_rgb'])
                        self.base['led'].pop('independent',None)
                    except (ValueError,TypeError):
                        self.prefs.pop('applied_rgb',None)
                        self.base['led'].update(colors=['#000000']*3,sync=True,brightness=100)
                        self.message(tr('Настройки RGB повреждены. Выбери цвет заново.'))
                else:
                    self.base['led'].update(colors=['#000000']*3,sync=self.cap['zones']!=3,brightness=100)
            self.data=deepcopy(self.base)
            for key in changes:
                if key not in ('steps','buttons') or len(old[key])==len(self.data[key]):self.data[key]=old[key]
            draft=self.drafts.pop(d['id'],None)
            if draft:
                name,edits=draft
                self.label=name
                for k,v in edits.items():
                    if k in ('buttons','steps') and len(v)!=len(self.base[k]):continue
                    if k=='led' and v['mode'] not in self.cap['modes']:continue
                    self.data[k]=v
                self.message(tr('Черновик восстановлен. Проверь изменения.'))
            self.zone=0;self.offset=0;self.rebuild()
        self.run(work,done,self.disconnected)
    def remember(self):
        if self.device and self.diff():
            self.drafts[self.device['id']]=(self.label,{k:deepcopy(self.data[k]) for k in self.diff()})
    def disconnected(self,e):
        self.remember()
        self.device=None;self.cap={};self.base={};self.data={};self.error=e;self.message('');self.rebuild()
    def diff(self):
        return {k for k in self.data if self.data[k]!=self.base.get(k)}
    def discard(self):
        return not self.diff() or self.prompt(tr('Есть изменения'),tr('Отменить неприменённые изменения?'))
    def reload(self,which=None):
        if self.discard():self.scan(which)
    def setpage(self,p,tab=None):
        animate=self.conf.get('animate',True) and self.isVisible() and not getattr(self,'intro',None)
        if getattr(self,'cover',None):
            self.cover.hide();self.cover.deleteLater();self.cover=None
        if animate:
            area=QRect(round(self.right),round(self.cy+118*self.s),round(494*self.s),round(881*self.s))
            snap=self.grab(area)
        self.page=p
        if tab is not None:self.tab=tab
        self.rebuild()
        if animate:
            cover=QLabel(self);self.cover=cover
            cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            cover.setGeometry(area);cover.setPixmap(snap)
            opacity=QGraphicsOpacityEffect(cover);cover.setGraphicsEffect(opacity)
            a=QPropertyAnimation(opacity,b'opacity',cover)
            a.setDuration(175);a.setStartValue(1.0);a.setEndValue(0.0)
            a.setEasingCurve(QEasingCurve.Type.InOutCubic)
            a.finished.connect(cover.hide)
            cover.show();cover.transition=a;play(a,self)
    def load_profile(self,name):
        if not self.discard():return
        d=deepcopy(self.profiles[name])
        try:
            if not isinstance(d,dict) or set(d)!=set(self.base):raise ValueError()
            if any(type(d[k]) is not int for k in ('dpi','hz')):raise ValueError()
            if not isinstance(d['steps'],list) or not all(type(v) is int for v in d['steps']):raise ValueError()
            if not isinstance(d['buttons'],list) or not all(isinstance(v,list) and len(v)==2 for v in d['buttons']):raise ValueError()
            if self.cap['modes']:hw.check_led(d['led'],self.cap)
            else:d['led']=deepcopy(self.base['led'])
            d['led'].pop('independent',None)
            pf.check(d,self.cap,self.base)
        except (ValueError,KeyError,TypeError):
            self.alert(tr('Профиль повреждён или несовместим с мышью. Текущие параметры сохранены.'));return
        self.previousZones=None
        if len(d['buttons'])!=len(self.base['buttons']) or len(d['steps'])!=len(self.base['steps']):
            self.alert(tr('Изменились возможности устройства. Обновите список.'));return
        self.label=name;self.data=d;self.zone=0;self.offset=0
        self.setpage(0,self.edit_tab())
        self.message(tr('Профиль загружен • нажмите «Применить»'))
    def edit_tab(self):
        changed=self.diff()
        if 'buttons' in changed and self.data['buttons']:return 1
        if changed & {'dpi','hz','steps'} and self.cap['dpis']:return 0
        if self.cap['modes']:return 2
        return 0 if self.cap['dpis'] else 1

    def commit_profiles(self,profiles,label,active=None):
        # Publish to the editor only once the atomic save has succeeded.
        candidate=dict(self.prefs,profiles=profiles)
        if active is not None:candidate['name']=active
        try:persist({**self.conf,self.device['id']:candidate})
        except Exception as e:
            self.alert(tr('Изменения профиля не сохранены. ')+str(e))
            return False
        self.prefs.update(candidate)
        self.profiles=profiles
        self.label=label
        return True

    def store_profile(self,new=False):
        name=self.label
        if new:
            name,ok=QInputDialog.getText(self,tr('Новый профиль'),tr('Название профиля'))
            if not ok or not name.strip():return
            name=name.strip()
            if not pf.valid_name(name):self.alert(pf.NAME_ERROR);return
            if name in self.profiles and not self.prompt(tr('Профили'),tr('Заменить профиль «')+name+'»?'):return
        if self.dbar is not None:self.dedit.editingFinished.emit()
        try:pf.check(self.data,self.cap,self.base)
        except (ValueError,TypeError,KeyError) as e:self.alert(e);return
        if self.commit_profiles({**self.profiles,name:deepcopy(self.data)},name):
            self.rebuild();self.message(tr('Профиль сохранён на компьютере'))
    def rename_profile(self):
        old=self.label
        if old not in self.profiles:return
        name,ok=QInputDialog.getText(self,tr('Переименовать профиль'),tr('Название профиля'),text=old)
        name=name.strip()
        if not ok or not name or name==old:return
        if not pf.valid_name(name):self.alert(pf.NAME_ERROR);return
        if name in self.profiles:self.alert(tr('Это имя уже занято.'));return
        updated=self.profiles.copy()
        updated[name]=updated.pop(old)
        active=name if self.prefs.get('name',tr('Рабочий стол'))==old else None
        if self.commit_profiles(updated,name,active):self.rebuild()
    def remove_profile(self):
        old=self.label
        if old not in self.profiles:return
        msg=tr('Удалить «')+old+tr('» с компьютера?')
        if self.diff():msg+=tr(' Неприменённые правки будут отменены.')
        if not self.prompt(tr('Профили'),msg):return
        updated=self.profiles.copy()
        del updated[old]
        active=self.prefs.get('name',tr('Рабочий стол'))
        if active==old:active=pf.unique_name(tr('Рабочий стол'),updated)
        if self.commit_profiles(updated,active,active):self.cancel()
    def startup(self):
        def finish(_):self.rebuild()
        self.run(lambda:background_set(not background_on()),finish)
    def switch_method(self):
        self.data['led']['transport']='auto' if self.transport()=='single' else 'single'
        self.rebuild()
    def apply(self):
        if not self.device or self.busy or self.cap.get('readonly'):return
        if self.picker is not None and not self.edit.hasAcceptableInput():
            self.message(tr('Введи шесть цифр HEX, например #00AACC'));self.edit.setFocus();return
        if self.dbar is not None:self.dedit.editingFinished.emit()
        new=deepcopy(self.data);cap=self.cap
        fields=self.diff()
        if self.tab==2 and cap['modes'] and (not cap['direct'] or self.prefs.get('applied_rgb') or 'led' in fields):
            fields.add('led')
        if not cap['modes']:fields.discard('led')
        if cap['direct'] and self.prefs.get('applied_rgb') and fields.intersection({'buttons','hz','steps'}):fields.add('led')
        if not fields:self.message(tr('Выберите цвет или эффект') if self.tab==2 else tr('Нет изменений'));return
        if cap['direct'] and 'led' in fields:
            self.prepare_light(new['led'])
        driver=fields-{'dpi','led'} if cap['direct'] else fields
        if 'buttons' in fields and [1,1] not in new['buttons']:
            self.alert(tr('Оставьте хотя бы одну левую кнопку.'));return
        if driver and not self.prompt(tr('Память G102') if cap['direct'] else tr('Запись через ratbagd'),tr('Записать изменения в профиль мыши? Это может изменить встроенную память. Во время записи не отключайте USB.')):return
        if cap['direct'] and new['led'].get('smart'):
            if 'dpi' in fields:fields.add('led')
            if 'led' in fields and not background_on() and not self.prompt('Smart RGB',tr('Фоновая служба отключена. Цвет изменится при применении. Для реакции на кнопку DPI включите «Восстановление RGB». Продолжить?')):return
        if cap['direct'] and 'led' in fields and not self.prefs.get('applied_rgb'):
            if not self.prompt(tr('Первое применение RGB'),tr('Если старый цвет задан другой программой, его нельзя прочитать и восстановить. Продолжить?')):return
        self.write_changes(new,fields)
    def choose(self,b,items,callback,current):
        menu=QMenu(self)
        menu.setMinimumWidth(b.width());menu.setFont(font(max(13,18*self.s)))
        menu.setStyleSheet('QMenu{background:#22262D;color:#EFF3F8;border:1px solid #424A57;padding:5px;border-radius:14px;font-size:%dpx;menu-scrollable:1}QMenu::item{padding:7px 21px;border-radius:9px}QMenu::item:selected{background:#35465E;color:#EFF3F8}'%max(13,int(18*self.s)))
        for key,label in items:
            act=menu.addAction(('✓  ' if key==current else '     ')+label)
            act.triggered.connect(lambda checked=False,k=key:callback(k))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(b.mapToGlobal(QPoint(0,b.height()+2)))
    def put(self,o,x,y,w,h,side='R'):
        self.widgets.append((o,x,y,w,h,side));o.show();return o
    def button(self,x,y,w,h,t,fn,style='normal',active=False,extra=None,side='R'):
        def invoke():
            if not self.busy:fn()
        return self.put(Btn(self,style,t,invoke,active,extra),x,y,w,h,side)
    def choice(self,y,items,val,fn,x=42,w=410,h=49,other=tr('Выбрать')):
        b=self.button(x,y,w,h,dict(items).get(val,other),lambda:self.choose(b,items,fn,val),'choice')
        return b
    def text(self,y,t,x=42,w=410,h=34,size=19,weight=500,c=FG,align=Qt.AlignmentFlag.AlignLeft):
        self.texts.append([y,t,x,w,h,size,weight,c,align])
        return self.texts[-1]
    def note(self,y,*lines):
        for i,v in enumerate(lines):self.text(y+i*29,v,size=18,weight=400,c=MUT)
    def place(self):
        self.s=min(1.16,self.height()/1024,self.width()/1310)
        s=self.s;self.right=self.width()-531*s;self.stageWidth=self.width()-548*s
        self.cy=max(0,(self.height()-1024*s)/2)
        for o,x,y,w,h,side in self.widgets:
            xx={'R':self.right,'L':0,'T':self.width()/2,'C':self.stageWidth/2,'W':self.width()}[side]+x*s
            yy=(self.cy if y>=100 else 0)+y*s
            o.setGeometry(round(xx),round(yy),round(w*s),round(h*s))
            if o is getattr(self,'dedit',None):
                o.setFont(font(60*s,700))
                o.setStyleSheet('QLineEdit{background:transparent;color:#BED4EE;border:1px solid transparent;border-radius:14px;selection-background-color:#24597B} QLineEdit:hover{background:#202125} QLineEdit:focus{border-color:#BED4EE}')
            elif isinstance(o,QLineEdit):
                o.setFont(font(19*s));o.setStyleSheet('QLineEdit{background:#0F1013;border:1px solid #44494F;border-radius:%dpx;color:#F4F7FA;selection-background-color:#35465E} QLineEdit:focus{border:1px solid #BED4EE}'%max(6,round(s*14)))
        self.update()
    def devicesMenu(self):
        items=[(d['id'],self.title(d)) for d in self.devs]+[('reload',tr('Обновить список'))]
        def select(k):
            if k=='reload':self.reload()
            elif k==self.device['id']:self.setpage(0)
            else:self.reload(k)
        self.choose(self.deviceBtn,items,select,self.device['id'])
    def moveMarker(self,kind,value):
        self.markers[kind]=value
        if kind=='nav':self.update(0,0,self.width(),math.ceil(self.s*97))
        else:self.update(int(self.right),int(self.cy+355*self.s),int(494*self.s),math.ceil(67*self.s))
    def refreshMarkers(self):
        for kind in ('nav','zone'):
            target=next((x+w/2 for b,x,y,w,h,side in self.widgets if isinstance(b,Btn) and b.style==kind and b.active),None)
            old=self.markers.get(kind)
            if kind in self.motion:
                anim=self.motion.pop(kind);anim.stop();anim.deleteLater()
            if old is not None and target is not None and old!=target and self.conf.get('animate',True):
                self.motion[kind]=glide(self,old,target,lambda v,k=kind:self.moveMarker(k,v),235)
            else:self.markers[kind]=target
    def rebuild(self):
        self.switchHistory={o.text():o.progress for o,*_ in self.widgets if isinstance(o,Btn) and o.style=='switch'}
        for o,*_ in self.widgets:
            o.hide();o.deleteLater()
        self.previewCache=None
        self.widgets=[];self.texts=[];self.anim.stop();self.liveEffect=False
        if self.page==4 and (not self.device or not self.cap['direct'] or self.data['led']['mode']!=1 or self.data['led']['sync']):self.page=0
        if self.page==3 and (not self.device or not self.cap['direct'] or self.data['led']['mode'] not in (1,10)):self.page=0
        self.led=None;self.picker=None;self.dbar=None
        self.selectZone=None;self.zoneY=None;self.hoverZone=-1;self.targets={};self.hoverButton=-1;self.unsetCursor()
        self.heading=tr('Подключение')
        if self.device:
            self.led=self.data['led']
            if self.cap.get('readonly') and self.page not in (2,5):self.page=0;self.tab=2
            self.deviceBtn=self.button(40,140,455,92,tr('Устройства'),self.devicesMenu,'device',side='L')
            self.deviceBtn.setToolTip(self.title(self.device)+tr(' · Выбрать устройство или обновить подключение'))
            for n,(i,t,key) in enumerate([(2,tr('Подсветка'),'light'),(1,tr('Назначения'),'assign'),(0,tr('Чувствительность'),'dpi')]):
                b=self.button(-248+165*n,0,158,97,(tr('Подсветка'),tr('Кнопки'),tr('Сенсор'))[n],lambda i=i:self.setpage(0,i),'nav',self.page in (0,3,4) and i==self.tab,key,'T')
                b.setToolTip(t)
                if i==0 and not self.cap['dpis'] or i==1 and not self.data['buttons']:
                    b.setEnabled(False);b.setToolTip(tr('Драйвер не предоставил доступ'))
            items=[(k,k) for k in self.profiles]+[('', tr('Создать профиль…'))]
            def showProfiles():self.choose(prof,items,lambda k:self.load_profile(k) if k else self.store_profile(True),self.label)
            pw=226
            prof=self.button(-pw-176,19,pw,58,self.label,showProfiles,'profile',side='W')
            prof.setToolTip(tr('Выбрать профиль · ')+self.label)
            if self.cap.get('readonly'):prof.hide()
            for i,(name,key) in enumerate([(tr('Профили'),'profiles'),(tr('Настройки'),'settings')],1):
                b=self.button(-149+(i-1)*68,20,57,57,name,lambda i=i:self.setpage(0 if self.page==i else i),'icon',self.page==i,key,'W')
                b.setToolTip(name)
                if i==1 and self.cap.get('readonly'):b.hide()
            if self.page==0:
                enabled=[self.sensitivity,self.buttons,self.lighting][self.tab]()
                if enabled:
                    self.button(41,908,157,58,tr('Отменить'),self.cancel,'link')
                    self.applyBtn=self.button(226,908,227,58,tr('Применить'),self.apply,'apply')
                    self.applyBtn.setToolTip(tr('Применить изменения ко всем разделам  ·  Ctrl+Enter'))
            elif self.page==1:self.profiles_ui()
            elif self.page==5:self.inspector()
            elif self.page==4:self.zone_tools()
            elif self.page==3 and self.cap['direct'] and self.led['mode'] in (1,10):self.calibration()
            else:self.settings()
            if self.data['dpi'] and self.data['hz']:
                self.stats=self.button(-171,908,342,58,tr('DPI и частота опроса'),lambda:self.setpage(0,0),'stats',side='C')
                self.stats.setToolTip(tr('Настроить чувствительность'))
        else:
            self.note(255,tr('Подключите мышь Logitech по USB,'),tr('через приёмник или Bluetooth.'))
            if self.error:
                self.note(355,tr('Не удалось получить доступ.'),tr('Переподключите USB после установки.'))
                self.button(42,432,410,48,tr('Подробности'),lambda:self.alert(self.error))
            self.button(42,535,410,56,tr('Повторить поиск'),self.reload,'apply')
            self.languageControl(686)
        self.refreshMarkers()
        self.place()
        if getattr(self,'intro',None) is not None:self.intro.raise_()
    def cancel(self):
        self.previousZones=None;self.data=deepcopy(self.base);self.label=self.prefs.get('name',tr('Рабочий стол'));self.zone=0;self.rebuild()
    def export_file(self):
        try:
            known=not self.cap['direct'] or bool(self.prefs.get('applied_rgb')) or 'led' in self.diff()
            blob=pf.pack(self.label,self.device,self.cap,self.base,self.data,known)
            path,_=QFileDialog.getSaveFileName(self,tr('Экспорт профиля'),self.label+'.mica','Micaform (*.mica)')
            if not path:return
            if not path.lower().endswith('.mica'):
                path+='.mica'
                if Path(path).exists() and not self.prompt(tr('Заменить файл?'),path):return
            atomic_write(Path(path),blob)
            self.message(tr('Профиль экспортирован') if known else tr('Экспортировано без неизвестного RGB'))
        except Exception as e:self.alert(e)
    def import_file(self):
        path,_=QFileDialog.getOpenFileName(self,tr('Импорт профиля'),'','Micaform (*.mica)')
        if not path:return
        try:
            if not Path(path).is_file():raise ValueError(tr('Выберите файл .mica'))
            with open(path,'rb') as f:
                name,data=pf.unpack(f.read(pf.LIMIT+1),self.device,self.cap,self.base)
            if not self.discard():return
            name=pf.unique_name(name,self.profiles)
            if not self.commit_profiles({**self.profiles,name:deepcopy(data)},name):return
            self.label=name;self.data=data;self.zone=0;self.offset=0;self.previousZones=None
            self.setpage(0,self.edit_tab())
            self.message(tr('Импортировано  ·  проверьте настройки и нажмите «Применить»'))
        except Exception as e:self.alert(e)
    def profiles_ui(self):
        self.heading=tr('Профили')
        self.text(219,tr('Текущий профиль'),size=18,c=MUT)
        self.text(219,str(len(self.profiles))+tr(' сохранено'),size=17,c=MUT,align=Qt.AlignmentFlag.AlignRight)
        items=[(k,k) for k in self.profiles]+[('', tr('Создать профиль…'))]
        self.choice(264,items,self.label,lambda k:self.load_profile(k) if k else self.store_profile(True),h=52,other=self.label)
        self.button(42,333,199,50,tr('Сохранить'),self.store_profile,'apply')
        self.button(253,333,199,50,tr('Создать копию'),lambda:self.store_profile(True))
        self.button(42,393,199,45,tr('Переименовать'),self.rename_profile,'link').setEnabled(self.label in self.profiles)
        self.button(253,393,199,45,tr('Удалить'),self.remove_profile,'link').setEnabled(self.label in self.profiles)
        self.text(471,tr('Обмен профилями'),size=23,weight=600)
        self.text(471,'.mica',size=18,weight=600,c=A,align=Qt.AlignmentFlag.AlignRight)
        self.note(519,tr('DPI, кнопки и подсветка для той же модели.'),tr('Импорт не меняет настройки мыши.'))
        self.button(42,601,199,51,tr('Импорт'),self.import_file)
        self.button(253,601,199,51,tr('Экспорт'),self.export_file)
        self.text(697,'Safe Mode',size=23,weight=600)
        self.text(697,tr('Включён'),c=GREEN,size=17,align=Qt.AlignmentFlag.AlignRight)
        paths=pf.history(FILE.parent,self.device)
        if paths:
            def stamp(path):return time.strftime('%d.%m.%Y   ·   %H:%M:%S',time.localtime(int(path.stem)/1e9))
            path=getattr(self,'backup_path',None)
            if path not in paths:path=paths[0]
            def select(v):self.backup_path=v;self.rebuild()
            self.choice(759,[(v,stamp(v)) for v in paths],path,select)
            try:
                entry=pf.get_snapshot(path,self.device,self.cap)
                source={'saved':tr('RGB из последней настройки приложения'),'native':tr('RGB под управлением мыши'),'unknown':tr('Предыдущий цвет неизвестен'),'device':tr('RGB из профиля устройства')}[entry['rgb']]
                self.note(824,source if 'led' in entry['fields'] else tr('Вернутся только изменённые параметры.'))
            except Exception:self.note(824,tr('Эта копия недоступна.'))
        else:
            self.note(765,tr('Перед записью сохраним настройки.'),tr('Здесь появятся последние 10 копий.'))
        self.button(42,893,410,56,tr('Восстановить из копии'),lambda:self.undo_profile(path),'apply').setEnabled(bool(paths))
    def undo_profile(self,path):
        try:
            r=pf.get_snapshot(path,self.device,self.cap)
            s=r['settings']
            fields=set(r['fields'])
            if r['rgb']=='unknown':fields.discard('led')
            if not fields:raise ValueError(tr('До этой записи цвет был неизвестен. Других изменений нет.'))
            names=dict(dpi=str(s['dpi'])+' DPI',hz=str(s['hz'])+tr(' Гц'),buttons=tr('назначения кнопок'),steps=tr('ступени DPI'),led=tr('подсветку'))
            note=', '.join(names[k] for k in sorted(fields))
            if 'led' in fields:
                note+='\n'+{'saved':tr('RGB из последней настройки приложения.'),'native':tr('Управление RGB вернётся мыши.'),'device':tr('RGB из профиля устройства.')}[r['rgb']]
            elif 'led' in r['fields']:note+=tr('\nНеизвестный RGB пропускается.')
            if self.diff():note+=tr('\nНесохранённые правки будут отменены.')
            if not self.prompt('Safe Mode',tr('Восстановить ')+note+tr('\n\nТекущее состояние тоже сохраним. Не отключайте мышь.')):return
            self.write_changes(deepcopy(self.base),fields,path)
        except Exception as e:self.alert(e)
    def write_changes(self,new,fields,restore=None):
        d,cap,base=self.device,self.cap,deepcopy(self.base)
        saved=deepcopy(self.prefs.get('applied_rgb'))
        self.message(tr('Восстановление…') if restore else tr('Сохранение копии и применение…'))
        for widget,*_ in self.widgets:widget.setEnabled(False)
        def work():return pf.transfer(FILE.parent,d,cap,base,new,set(fields),saved,restore)
        def finish(result):
            self.cap,self.base,route,changed=result
            self.data=deepcopy(self.base)
            self.backup_path=None;self.previousZones=None;self.zone=0
            if 'led' in changed:
                self.prefs['last']=deepcopy(self.base['led'])
                if cap['direct']:self.prefs['applied_rgb']=deepcopy(self.base['led'])
            if restore:self.label=pf.unique_name(tr('Восстановлено'),self.profiles)
            self.prefs['name']=self.label
            self.profiles[self.label]=deepcopy(self.data)
            saved_ok=self.save();self.rebuild()
            if not saved_ok:self.message(tr('Применено только на мыши'));return
            if restore:self.message(tr('Настройки из копии восстановлены'))
            elif changed=={'led'}:self.message(tr('RGB отправлен')+('  ·  '+ROUTES[route] if route else ''))
            else:self.message(tr('Настройки применены  ·  копия сохранена'))
        def fail(e):
            self.backup_path=None;self.rebuild();self.message('');self.alert(e)
        self.run(work,finish,fail)
    def inspector(self):
        self.heading=tr('Устройство')
        c=self.cap
        self.text(220,self.title(self.device),size=22,weight=600,c=A)
        self.note(266,self.device['model'].upper(),connection(self.device)+'   ·   '+('HID++' if c['direct'] else 'ratbagd' if c.get('profile') else tr('Нет драйвера')))
        self.text(351,tr('Прошивка'),c=MUT)
        self.text(351,self.fw,x=182,w=270,align=Qt.AlignmentFlag.AlignRight)
        self.text(402,tr('Доступно'),c=MUT)
        self.text(402,tr('Кнопки   {}    ·    Зоны RGB   {}').format(len(self.base['buttons']), c['zones']),x=158,w=294,align=Qt.AlignmentFlag.AlignRight)
        self.text(464,tr('Частота опроса'),size=22,weight=600)
        self.note(518,tr('Задано в мыши    ')+(str(self.base['hz'])+tr(' Гц') if self.base['hz'] else tr('Нет данных')),self.measured)
        if c['direct']:
            self.button(42,603,410,50,tr('Измерить за 4 секунды'),self.measure)
            self.note(668,tr('Двигайте мышь кругами во время теста.'))
        self.text(732,tr('Встроенная память'),size=22,weight=600)
        if c['direct'] and c['profile']:
            self.note(782,tr('Кнопки, ступени DPI и частота — в мыши.'),tr('Текущий DPI и цвет задаёт приложение.'))
        else:self.note(782,tr('Тип хранения драйвер не сообщил.'))
        self.button(42,905,410,53,tr('Назад'),lambda:self.setpage(2))
    def inspect_device(self):
        self.measured=tr('Пик за 0,5 с    —') if self.cap['direct'] else tr('Измерение недоступно')
        self.fw=tr('Запрос…')
        self.setpage(5)
        def show(v):self.fw=v;self.rebuild()
        self.run(lambda:hw.firmware(self.device),show,lambda e:show(tr('Нет данных')))
    def measure(self):
        self.measured=tr('Двигайте мышь по кругу…');self.rebuild()
        def show(v):self.measured=v;self.rebuild()
        def error(e):show(tr('Нет результата'));self.alert(e)
        self.run(lambda:hw.report_rate(self.device),lambda hz:show(tr('Пик за 0,5 с    ≈ {} Гц').format(hz)),error)
    def dpi_match(self):
        dlg=QDialog(self);dlg.setWindowTitle('DPI Match')
        form=QFormLayout(dlg);form.setContentsMargins(25,22,25,22);form.setSpacing(15)
        form.addRow(QLabel(tr('Укажите измеренный DPI обоих сенсоров.\nДля новой мыши используйте замер при известной настройке.')))
        old,nominal,actual=[QSpinBox() for _ in range(3)]
        label=QLabel()
        def result():
            target=old.value()*nominal.value()/actual.value()
            value=min(self.cap['dpis'],key=lambda x:abs(x-target))
            label.setText(tr('Ближайшая ступень   {} DPI     ·     ошибка {:+.2f}%').format(value, (value / target - 1) * 100))
            return value
        for title,box in zip([tr('Старая мышь, замер'),tr('Новая мышь, задано'),tr('Новая мышь, замер')],(old,nominal,actual)):
            box.setRange(1,200000);box.setValue(self.data['dpi']);box.valueChanged.connect(result)
            form.addRow(title,box)
        form.addRow(label);result()
        ok=QPushButton(tr('Подставить в настройки'));ok.clicked.connect(dlg.accept);form.addRow(ok)
        if dlg.exec():self.change('dpi',result())
        dlg.deleteLater()
    def smart_rgb(self):
        led=self.led
        levels=sorted(set(self.data['steps']+[self.data['dpi']])-{0})
        table=deepcopy(led.get('smart',{}))
        dlg=QDialog(self);dlg.setWindowTitle('Smart RGB')
        form=QFormLayout(dlg);form.setContentsMargins(24,22,24,22);form.setSpacing(12)
        form.addRow(QLabel(tr('Цвет для каждого DPI   ·   G102 LIGHTSYNC\nБез привязки используется обычный эффект.\nДля смены цвета кнопкой нужна фоновая служба.')))
        def row(n):
            key=str(n);btn=QPushButton();btn.setMinimumWidth(166)
            def refresh():
                c=table.get(key)
                btn.setText(c or tr('Выбрать цвет'))
                fg='#101820' if c and QColor(c).lightnessF()>.5 else '#fff'
                btn.setStyleSheet('background-color:'+c+';color:'+fg+';padding:6px;border-radius:9px;' if c else '')
            def edit():
                color=QColorDialog.getColor(QColor(table.get(key,A)),dlg,tr('Цвет для ')+key+' DPI',QColorDialog.ColorDialogOption.DontUseNativeDialog)
                if color.isValid():table[key]=color.name().upper();refresh()
            btn.clicked.connect(edit);refresh()
            clear=QPushButton(tr('Сбросить'))
            def reset():table.pop(key,None);refresh()
            clear.clicked.connect(reset)
            line=QHBoxLayout();line.addWidget(btn);line.addWidget(clear)
            form.addRow(key+' DPI',line)
        for n in sorted(set(levels)|{int(k) for k in table}):row(n)
        if not background_on():
            button=QPushButton(tr('Включить фоновое восстановление RGB'))
            def enable():
                try:background_set(True);button.setEnabled(False);button.setText(tr('Служба включена'))
                except Exception as e:self.alert(e)
            button.clicked.connect(enable);form.addRow(button)
        save=QPushButton(tr('Готово'));save.clicked.connect(dlg.accept);form.addRow(save)
        if dlg.exec():
            if table:
                led['smart']=table
                if led['mode']==-1:led['mode']=1
            else:led.pop('smart',None)
            self.rebuild();self.message(tr('Для записи нажмите «Применить»'))
        dlg.deleteLater()
    def languageControl(self,y):
        items=[('auto',tr('Системный')),('en','English'),('ru','Русский')]
        def select(code):
            if code == i18n.preference():return
            try:
                i18n.PREFERENCE.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                atomic_write(i18n.PREFERENCE,code.encode('ascii'))
            except OSError as exc:
                self.alert(exc)
                return
            self.rebuild()
            self.message(tr('Перезапустите Micaform для смены языка.'))
        self.text(y,tr('Язык'),w=174,h=48)
        self.choice(y,items,i18n.preference(),select,x=217,w=235,h=48)

    def settings(self):
        self.heading=tr('Настройки')
        def snow():
            previous=self.conf.get('menu_snow',True)
            self.conf['menu_snow']=not previous
            if not self.save():self.conf['menu_snow']=previous
            self.syncSnow();self.rebuild()
        self.text(205,tr('Снег в меню'))
        self.button(392,206,60,32,tr('Снег в меню'),snow,'switch',self.conf.get('menu_snow',True))
        self.text(256,tr('Анимация интерфейса и RGB'))
        def toggle():
            self.conf['animate']=not self.conf.get('animate',True);self.save();self.rebuild()
        self.button(392,258,60,32,tr('Анимация'),toggle,'switch',self.conf.get('animate',True))
        if self.cap['direct']:
            self.text(319,tr('Восстановление RGB'))
            self.button(392,319,60,32,tr('Восстановление RGB'),self.startup,'switch',background_on())
            self.note(358,tr('При входе и подключении мыши.'),tr('Нужно для Smart RGB в фоне.'))
            self.text(438,tr('Отправлять зоны по одной'))
            self.button(392,437,60,32,tr('Отправлять зоны по одной'),self.switch_method,'switch',self.transport()=='single')
            self.note(474,tr('Нажмите «Применить» в разделе «Подсветка».'))
        self.text(525,tr('Подключение'),size=22,weight=600)
        self.note(582,self.device['model'].upper(),('HID++  •  '+self.device['direct'][0] if self.cap['direct'] else (tr('Только обнаружение') if self.cap.get('readonly') else 'ratbagd  •  D-Bus')),
                  (tr('Настройки недоступны') if self.cap.get('readonly') else tr('{} DPI    •    {} Гц    •    RGB-зон  {}').format(self.base['dpi'], self.base['hz'], self.cap['zones'])),tr('Профиль мыши  •  ')+(tr('доступен') if self.cap['profile'] else tr('недоступен')))
        self.button(42,741,199,51,tr('Инспектор'),self.inspect_device)
        self.button(253,741,199,51,tr('Обновить'),self.reload)
        if self.cap.get('note'):self.button(42,814,410,48,tr('Ошибка драйвера'),lambda:self.alert(self.cap['note']))
        self.languageControl(877)
        self.note(937,'Micaform  0.0.2    ·    Linux')
    def change(self,key,val):
        self.data[key]=val;self.rebuild()
    def sensitivity(self):
        self.heading=tr('Чувствительность')
        c=self.cap;d=self.data;ls=c['dpis']
        if not ls:
            self.note(260,tr('Драйвер не предоставляет доступ к DPI.'));return False
        self.text(304,'DPI',size=17,weight=600,c=MUT,align=Qt.AlignmentFlag.AlignCenter)
        self.dedit=self.put(QLineEdit(str(d['dpi']),self),102,228,290,84)
        self.dedit.setAccessibleName(tr('Текущий DPI'))
        self.dedit.setToolTip(tr('Введите значение или переместите ползунок'))
        presets=[]
        self.dedit.setAlignment(Qt.AlignmentFlag.AlignCenter);self.dedit.setValidator(QIntValidator(0,999999,self.dedit))
        def slide(v):
            d['dpi']=ls[v];self.dedit.setText(str(ls[v]))
            for button,n in presets:
                button.active=n==ls[v];button.update()
            self.update()
        editor=self.dedit
        def typed():
            if self.dbar is None or self.dedit is not editor or self.data is not d:return
            v=int(self.dedit.text()) if self.dedit.text().isdecimal() else d['dpi']
            n=min(range(len(ls)),key=lambda i:abs(ls[i]-v))
            self.dbar.setValue(n);slide(n)
            if ls[n]!=v:self.message(tr('Ближайшее доступное значение — {} DPI').format(ls[n]))
        self.dedit.editingFinished.connect(typed)
        self.dbar=self.put(Bar(self,len(ls)-1,min(range(len(ls)),key=lambda i:abs(ls[i]-d['dpi'])),slide),42,366,410,38)
        self.text(397,str(ls[0]),size=16,c=MUT);self.text(397,str(ls[-1]),size=16,c=MUT,align=Qt.AlignmentFlag.AlignRight)
        vals=[x for x in d['steps'] if x and x in ls][:5] or [x for x in (400,800,1600,3200) if x in ls]
        for i,v in enumerate(vals):
            w=416/len(vals)
            b=self.button(42+w*i,449,w-6,47,str(v),lambda v=v:self.change('dpi',v),'normal',d['dpi']==v)
            presets.append((b,v))
        if c['rates'] and c['profile']:
            self.text(533,tr('Частота опроса'),c=MUT)
            self.choice(524,[(v,str(v)+tr(' Гц')) for v in c['rates']],d['hz'],lambda v:self.change('hz',v),251,201,52)
        if c['profile'] and c.get('stages') and d['steps']:
            self.text(614,tr('Ступени кнопки DPI'),c=MUT)
            def setstep(i,v):d['steps'][i]=v;self.rebuild()
            stages=d['steps'][:5]
            for i,v in enumerate(stages):
                w=416/len(stages)
                opts=c['stage_options'][i] if not c['direct'] and c.get('stage_options') else c['stages']
                choices=([(0,tr('Выкл.'))] if c['can_off'][i] else [])+[(x,str(x)) for x in opts]
                b=self.choice(671,choices,v,lambda val,i=i:setstep(i,val),42+w*i,w-6,51,str(v) if v else tr('Выкл.'))
                b.style='stage'
                b.setToolTip(tr('Ступень {} · Изменить значение DPI').format(i + 1))
                b.setAccessibleName(tr('Ступень {}, {}').format(i + 1, b.text()))
        self.text(768,tr('Инструменты'),c=MUT)
        self.button(42,816,201,49,'DPI Match',self.dpi_match)
        if c['direct'] and 1 in c['modes']:
            self.button(251,816,201,49,'Smart RGB',self.smart_rgb,active=bool(self.led.get('smart')))
        return True
    def buttons(self):
        self.heading=tr('Назначения кнопок')
        vals=self.data['buttons']
        if not vals:
            self.note(263,tr('Нет доступа к кнопкам.'),tr('Обновите подключение.'));return False
        def change(i,v):vals[i]=list(v);self.rebuild()
        for row,i in enumerate(range(self.offset,min(len(vals),self.offset+6))):
            y=213+row*99
            label=BTN[i] if self.cap['direct'] and i<len(BTN) else tr('Кнопка ')+str(i+1)
            self.text(y,f'{i+1}     '+label,size=18,c=MUT)
            opts=[(k,v) for k,v in hw.KEYS.items() if k[0] in self.cap['allowed'][i]]
            current=tuple(vals[i]) if isinstance(vals[i][1],int) else None
            b=self.choice(y+35,opts,current,lambda val,i=i:change(i,val),h=46,other=tr('Особое действие'))
            b.setAccessibleName(label)
            if self.cap['direct'] and i<6:self.targets[i]=b
            if current==(1,1) and vals.count([1,1])==1:
                b.setEnabled(False);b.setToolTip(tr('Сначала назначьте левый клик ещё одной кнопке'))
        if len(vals)>6:
            def more():self.offset=self.offset+6 if self.offset+6<len(vals) else 0;self.rebuild()
            self.button(42,823,410,44,tr('Следующие кнопки'),more)
        else:self.note(829,tr('Выберите кнопку на схеме мыши.'))
        return True
    def calibration(self):
        L=self.led
        self.heading=tr('Калибровка')
        self.button(325,150,127,45,tr('Назад'),lambda:self.setpage(0,2),'link')
        split=L['mode']==1 and not L['sync']
        def render():
            cols=hw.static_colors(L)
            for i,tag in enumerate(tags):tag[1]='#'+cols[i].hex().upper()
            self.update()
        tags=[]
        self.text(214,tr('Цвета зон после коррекции'),size=18,c=MUT)
        for i,col in enumerate(hw.static_colors(L)):
            tags.append(self.text(249,'#'+col.hex().upper(),42+i*140,130,38,21,600))
        def slider(row,key,name,lo,hi,initial):
            y=307+row*79
            def label(v):return f'{v/100:.2f}' if key=='gamma' else f'{v}%'
            def adjust(v):
                v+=lo
                if isinstance(key,int):
                    L.setdefault('balance',[100]*3)[key]=v
                    if L['balance']==[100]*3:L.pop('balance')
                else:
                    if v==lo:L.pop(key,None)
                    else:L[key]=v
                value[1]=label(v);render()
            self.text(y,name,size=18,c=MUT)
            value=self.text(y,label(initial),340,112,34,19,600,FG,Qt.AlignmentFlag.AlignRight)
            self.put(Bar(self,hi-lo,initial-lo,adjust),42,y+32,410,36).setAccessibleName(name)
        for i,name in enumerate((tr('Красный'),tr('Зелёный'),tr('Синий'))):
            slider(i,i,name,0,150,L.get('balance',[100]*3)[i])
        slider(3,'gamma',tr('Гамма'),100,250,L.get('gamma',100))
        if split:
            slider(4,'white_trim',tr('Приглушить белый'),0,100,L.get('white_trim',0))
            def flip():
                if L.get('mirror'):L.pop('mirror')
                else:L['mirror']=True
                self.rebuild()
            self.text(714,tr('Поменять края местами'),size=18)
            self.button(395,715,57,32,tr('Поменять края местами'),flip,'switch',L.get('mirror',False))
            self.text(764,tr('Проверить одну зону на 8 секунд'),size=17,c=MUT)
            for i,name in enumerate((tr('Левая'),tr('Центр'),tr('Правая'))):
                self.button(42+i*140,808,130,46,name,lambda i=i:self.preview(1<<i))
        else:
            self.note(660,tr('Гамма меняет промежуточные оттенки.'),tr('Для проверки отдельных светодиодов'),tr('выбери постоянный цвет и отключи'),tr('синхронизацию зон.'))
        def reset():
            for key in ('balance','gamma','white_trim','mirror'):L.pop(key,None)
            self.rebuild()
        self.button(42,908,164,58,tr('Сбросить'),reset,'link')
        self.button(226,908,227,58,tr('Применить'),self.apply,'apply')
    def zone_tools(self):
        L=self.led
        self.heading=tr('Три зоны')
        self.button(325,150,127,45,tr('Назад'),lambda:self.setpage(0,2),'link')
        names=[tr('Левая'),tr('Центр'),tr('Правая')]
        self.text(216,tr('Сохранить яркость зоны'),c=MUT)
        chosen=L.get('focus',1)
        def select(n):
            L['focus']=n
            self.rebuild()
        for i,name in enumerate(names):
            self.button(42+i*140,260,130,49,name,lambda i=i:select(i),'normal',chosen==i)
        self.text(330,tr('Приглушить остальные'),size=18,c=MUT)
        strength=L.get('attenuation',0)
        value=self.text(330,str(strength)+'%',344,108,34,19,600,FG,Qt.AlignmentFlag.AlignRight)
        def adjust(v):
            if v:L['attenuation']=v
            else:L.pop('attenuation',None)
            value[1]=str(v)+'%'
            for row,c in zip(rows,hw.static_colors(L)):row[1]='#'+c.hex().upper()
            self.update()
        self.put(Bar(self,100,strength,adjust),42,370,410,36).setAccessibleName(tr('Приглушить остальные'))
        rows=[]
        for i,c in enumerate(hw.static_colors(L)):
            rows.append(self.text(419,'#'+c.hex().upper(),71+i*140,108,34,18,600))
        self.text(476,tr('Передача RGB'),c=MUT)
        def change(v):
            L['transport']=v
            self.rebuild()
        self.choice(516,list(ROUTES.items()),self.transport(),change)
        self.text(597,tr('Проверка на мыши'),size=21,weight=600)
        self.text(635,tr('Выбери одну зону или пару на 8 секунд.'),size=17,c=MUT)
        for i,name in enumerate(names):
            self.button(42+140*i,684,130,47,name,lambda i=i:self.preview(1<<i))
        for i,(name,mask) in enumerate([(tr('Л + Ц'),3),(tr('Л + П'),5),(tr('Ц + П'),6)]):
            b=self.button(42+140*i,740,130,47,name,lambda mask=mask:self.preview(mask))
            b.setToolTip(tr(' и ').join(names[n] for n in range(3) if mask&(1<<n)))
        self.button(42,798,410,52,tr('Проверить все три'),lambda:self.preview(7))
        def reset():
            for k in ('focus','attenuation'):L.pop(k,None)
            L['transport']='auto';self.rebuild()
        self.button(42,908,164,58,tr('Сбросить'),reset,'link')
        self.button(226,908,227,58,tr('Применить'),self.apply,'apply')
    def transport(self):
        return self.led.get('transport','single' if self.prefs.get('individual',self.led.get('individual')) else 'auto')
    def prepare_light(self,L):
        route=self.transport()
        L['individual']=route=='single'
        L['transport']=route
    def preview(self,mask):
        if self.busy:return
        dev=self.device
        L=deepcopy(self.led)
        L.pop('smart',None)
        self.prepare_light(L)
        if not any(any(c) for c in hw.static_colors(L,mask)):
            self.message(tr('Для проверки выбери цвет и яркость зоны'));return
        saved=deepcopy(self.prefs.get('applied_rgb'))
        stop=threading.Event()
        self.testStop=stop
        self.testMask=mask
        def work():
            with hw.link(dev) as h:
                h.capabilities()
                owner=h.cmd(h.rgb,5)[1]
                if owner and not saved:raise IOError(tr('Сначала примените свой цвет, чтобы его можно было восстановить.'))
                try:
                    route=h.light(L,mask)
                    stop.wait(8)
                finally:
                    h.light(saved if owner else dict(hw.RGB,mode=-1))
            return route
        deadline=time.monotonic()+8.2
        timer=QTimer(self)
        def tick():
            remaining=max(0,math.ceil(deadline-time.monotonic()))
            self.status=tr('Проверка подсветки   ·   {} с   ·   Esc для возврата').format(min(8, remaining)) if remaining and not stop.is_set() else tr('Восстановление подсветки…')
            self.update()
        self.notice.stop()
        timer.timeout.connect(tick);timer.start(125);tick()
        for widget,*_ in self.widgets:widget.setEnabled(False)
        cancel=Btn(self,'apply',tr('Завершить проверку'),stop.set)
        self.put(cancel,42,908,410,58)
        self.place()
        def finish(route=None,error=None):
            timer.stop();timer.deleteLater()
            self.testStop=None;self.testMask=None
            self.rebuild()
            self.message('' if error else tr('Подсветка восстановлена  ·  ')+ROUTES.get(route,'RGB'))
            if error:self.alert(error)
        self.run(work,finish,lambda error:finish(error=error))
    def unavailable(self):
        c=self.cap
        readonly=c.get('readonly')
        self.heading=tr('Подключение') if readonly else tr('Подсветка')
        if self.device.get('other'):
            title=tr('Эта мышь не поддерживается')
            lines=[tr('Micaform настраивает мыши Logitech.'),tr('Подключи мышь Logitech или выбери'),tr('её в списке устройств сверху.')]
        elif c.get('no_rgb'):
            title=tr('RGB не поддерживается')
            lines=([tr('В этой модели нет RGB-подсветки.'),tr('Доступные настройки мыши'),tr('можно изменить в соседних разделах.')] if not readonly else [tr('В этой модели нет RGB-подсветки.'),tr('Драйвер также не предоставил'),tr('доступ к настройкам мыши.')])
        elif readonly:
            title=tr('Нет доступа к настройкам')
            lines=[tr('Linux видит мышь, но драйвер'),tr('не предоставил доступ к настройкам.'),tr('Мышью можно пользоваться как обычно.')]
        else:
            title=tr('Подсветка недоступна')
            lines=[tr('Драйвер не передал данные о зонах.'),tr('Возможно, этой модели нужен'),tr('другой способ подключения.')]
        self.text(353,title,size=26,weight=600,h=45)
        self.note(420,*lines)
        self.text(578,tr('Устройство'),size=17,c=MUT)
        self.text(616,self.title(self.device),size=21,weight=600)
        self.text(655,connection(self.device)+'    ·    '+self.device['model'].split(':')[1].upper()+' : '+self.device['model'].split(':')[2].upper(),size=17,c=MUT)
        if readonly:
            self.button(42,768,410,58,tr('Проверить подключение'),self.reload,'apply')
            if self.device.get('other'):self.button(42,848,410,51,tr('Выбрать устройство'),self.devicesMenu,'link')
            else:self.button(42,848,410,51,tr('Подробнее'),self.details,'link')
        else:
            if c['dpis']:self.button(42,768,410,58,tr('Настроить DPI'),lambda:self.setpage(0,0),'apply')
            if self.data['buttons']:self.button(42,848,410,51,tr('Назначить кнопки'),lambda:self.setpage(0,1))
        return False
    def details(self):
        text=tr('Для настройки нужен совместимый драйвер. Проверь подключение мыши и службу ratbagd. Если используется приёмник, разбуди мышь и обнови список.')
        if ':c092:' in self.device['model']:text=tr('Переподключи G102 к USB и обнови список устройств.')
        if self.cap.get('note'):text+='\n\n'+self.cap['note'][:320]
        QMessageBox.information(self,tr('Подключение'),text)
    def generic_mouse(self,p,w):
        d=self.device
        photo=d.get('photo') if d and 'photo' in d else hw.photo_for(d)
        product=photo['file'] if photo else None
        p.save();p.translate(w/2,499)
        # Fit the product itself, not the transparent margins in the catalogue.
        if product and product not in self.productCache:
            if len(self.productCache)>=3:self.productCache.pop(next(iter(self.productCache)))
            self.productCache[product]=QPixmap(str(HERE/product))
        pic=self.productCache.get(product)
        if pic and not pic.isNull():
            x,y,bw,bh=photo.get('bounds',(0,0,pic.width(),pic.height()))
            scale=min(650/bw,574/bh)
            width,height=bw*scale,bh*scale
            # Ground the silhouette even for low, side-on photographs.
            for dy,rx,ry,opacity in [(6,width*.68,59,105),(-6,width*.51,24,135)]:
                p.save();p.translate(0,height/2+dy);p.scale(rx,ry)
                shadow=QRadialGradient(0,0,1)
                shadow.setColorAt(.05,QColor(0,0,0,opacity));shadow.setColorAt(1,QColor(0,0,0,0))
                p.setPen(Qt.PenStyle.NoPen);p.setBrush(shadow);p.drawEllipse(QPointF(),1,1);p.restore()
            margin=round(min(bw,bh)*.048)
            source=QRect(x-margin,y-margin,bw+2*margin,bh+2*margin).intersected(pic.rect())
            factor=scale*p.deviceTransform().m11()
            fit=pic.copy(source).scaled(max(1,round(source.width()*factor)),max(1,round(source.height()*factor)),
                Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            target=rect((source.x()-x-bw/2)*scale,(source.y()-y-bh/2)*scale,source.width()*scale,source.height()*scale)
            p.drawPixmap(target,fit,QRectF(fit.rect()))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            question=QPainterPath()
            question.addText(0,0,font(495,700),'?')
            center=question.boundingRect().center()
            p.save();p.translate(-center)
            p.fillPath(question,grad(0,question.boundingRect().top(),0,question.boundingRect().bottom(),'#B6C0CB','#717E8E'))
            p.restore()

        p.restore()
    def lighting(self):
        self.heading=tr('Подсветка')
        L=self.led;c=self.cap;mode=L['mode'];nz=c['zones']
        if not nz or not c['modes']:return self.unavailable()
        if mode in (1,10) and c['direct']:
            self.button(317,150,140,45,tr('Калибровка'),lambda:self.setpage(3),'link')
        def selectZone(i):
            if i<0:
                if not L['sync']:
                    self.previousZones=list(L['colors'])
                    L['sync']=True;L['colors']=[L['colors'][self.zone]]*3;self.zone=0
            else:
                if L['sync']:
                    L['colors']=self.previousZones or [L['colors'][0]]*3
                    self.previousZones=None
                self.zone=i;L['sync']=False
            self.rebuild()
        def effect(v):
            L['mode']=v
            if v==-1:L.pop('smart',None)
            if v not in (0,-1) and not L['brightness']:L['brightness']=65
            if v!=1:self.zone=0
            self.rebuild()
        self.text(212,tr('Эффект'),c=MUT)
        if L.get('smart'):
            self.button(272,203,180,45,'Smart RGB',self.smart_rgb,'link')
        if mode==1 and nz>1:
            opts=[tr('Все'),tr('Левая'),tr('Центр'),tr('Правая')] if c['direct'] else [tr('Все')]+[tr('Зона ')+str(i+1) for i in range(nz)]
            if c['direct']:
                self.selectZone=selectZone
            self.text(320,tr('Зона'),c=MUT)
            if c['direct'] and not L['sync']:
                self.button(262,313,190,43,tr('Настройка зон  ›'),lambda:self.setpage(4),'link').setToolTip(tr('Передача RGB, коррекция и проверка пар'))
            self.zoneY=362
            w=402/len(opts)
            for i,t in enumerate(opts):
                self.button(46+w*i,366,w,46,t,lambda i=i:selectZone(i-1),'zone',(-1 if L['sync'] else self.zone)==i-1,i-1)
        elif mode not in (0,-1):
            self.text(325,tr('Зона'),c=MUT)
            self.text(366,tr('Вся мышь'),size=20)
        self.choice(251,[(m,n) for m,n in hw.EFFECTS.items() if m in c['modes']],mode,effect,h=53)
        if mode in (0,-1):
            self.note(350,*([tr('После применения свет погаснет.')] if mode==0 else [tr('Вернуть управление подсветкой'),tr('встроенному профилю G102.')]))
            return True
        if mode in (1,10) and c['depth']:
            if mode==10:self.zone=0
            co=QColor(L['colors'][self.zone])
            self.hsv=(max(0,co.hsvHueF()),1 if co.value()==0 else co.hsvSaturationF(),co.valueF())
            self.picker=self.put(Picker(self),41,443,412,167)
            self.hue=self.put(Picker(self,True),41,614,412,33)
            self.chip=self.button(42,661,47,47,tr('Выбрать цвет'),self.colorDialog,'chip',True,co)
            self.chip.setToolTip(tr('Открыть палитру'))
            self.edit=self.put(QLineEdit(co.name().upper(),self),99,661,142,47)
            self.edit.setToolTip(tr('Цвет предпросмотра в формате HEX. Мышь не передаёт текущий RGB.'))
            self.edit.setMaxLength(7);self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.edit.setValidator(QRegularExpressionValidator(QRegularExpression('#?[a-fA-F0-9]{6}'),self.edit))
            self.edit.textEdited.connect(self.hexEdited)
            self.edit.editingFinished.connect(lambda edit=self.edit,zone=self.zone:edit.setText(L['colors'][zone]))
            for i,(v,name) in enumerate(SWATCHES):
                chip=self.button(253+i*34,668,33,33,v,lambda v=v:self.setColor(QColor(v)),'chip',False,v)
                chip.setToolTip(name+'  ·  '+v)
                chip.setAccessibleName(name)
        else:
            self.text(488,tr('Направление') if mode==4 else tr('Предпросмотр'))
            if mode==4:
                for i,t in enumerate((tr('Вправо'),tr('Влево'))):
                    def direction(v):L['reverse']=v;self.rebuild()
                    self.button(42+207*i,541,203,48,t,lambda i=i:direction(bool(i)),'normal',bool(i)==L['reverse'])
            else:self.note(606,tr('Цвета меняются автоматически.'))
        def brightness(v):
            L['brightness']=v;per[1]=str(v)+'%';self.update()
        if mode==1 and nz==3 and c['direct'] and not L['sync']:
            self.text(721,tr('Яркость'),w=115,size=18,c=MUT)
            per=self.text(721,str(L['brightness'])+'%',385,67,34,18,500,FG,Qt.AlignmentFlag.AlignRight)
            self.put(Bar(self,100,L['brightness'],brightness),155,721,225,34).setAccessibleName(tr('Общая яркость'))
            gain=L.get('zone_levels',[100]*3)[self.zone]
            def adjust(v):
                levels=L.setdefault('zone_levels',[100]*3)
                levels[self.zone]=v
                if levels==[100]*3:L.pop('zone_levels',None)
                value[1]=str(v)+'%';self.update()
            self.text(769,[tr('Левая'),tr('Центр'),tr('Правая')][self.zone],w=115,size=18,c=MUT)
            value=self.text(769,str(gain)+'%',385,67,34,18,500,FG,Qt.AlignmentFlag.AlignRight)
            bar=self.put(Bar(self,100,gain,adjust),155,769,225,34)
            bar.setAccessibleName(tr('Яркость зоны'))
            bar.setToolTip(tr('Яркость выбранной зоны относительно общей'))
        else:
            self.text(728,tr('Яркость'),c=MUT);per=self.text(728,str(L['brightness'])+'%',385,67,34,19,500,FG,Qt.AlignmentFlag.AlignRight)
            self.put(Bar(self,100,L['brightness'],brightness),42,763,410,36).setAccessibleName(tr('Яркость'))
        if mode==1 and nz>1:
            self.text(820,tr('Один цвет для всех зон'),weight=400)
            self.button(395,822,57,32,tr('Синхронизация зон'),lambda:selectZone(0 if L['sync'] else -1),'switch',L['sync'])
        elif mode in (10,3,4,14):
            def period(v):
                L['period']=1000+v*500;dur[1]=tr('{:g} с').format(L['period'] / 1000);self.update()
            self.text(806,tr('Период'),c=MUT);dur=self.text(806,tr('{:g} с').format(L['period'] / 1000),376,76,34,19,600,FG,Qt.AlignmentFlag.AlignRight)
            self.put(Bar(self,118,(L['period']-1000)//500,period),42,839,410,35).setAccessibleName(tr('Период эффекта'))
            if self.conf.get('animate',True):
                self.liveEffect=True
                if self.isVisible() and not self.isMinimized():self.anim.start(frameMs(self,60))
        return True
    def colorDialog(self):
        c=QColorDialog.getColor(QColor(self.led['colors'][self.zone]),self,tr('Цвет RGB'),QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid():self.setColor(c)
    def hexEdited(self,v):
        v=v.lstrip('#')
        if len(v)==6 and QColor.isValidColorName('#'+v):self.setColor(QColor('#'+v),False)
    def setColor(self,c,edit=True):
        self.hsv=(max(0,c.hsvHueF()),c.hsvSaturationF(),c.valueF())
        self.storeRGB(c,edit)
    def setHSV(self,hsv,edit=True):
        self.hsv=hsv
        self.storeRGB(QColor.fromHsvF(*hsv),edit)
    def storeRGB(self,c,edit):
        v=c.name().upper()
        self.led['colors'][self.zone]=v
        if self.led['sync']:
            self.previousZones=None
            self.led['colors']=[v]*3
        if edit:self.edit.setText(v)
        self.chip.extra=c;self.chip.update();self.picker.update();self.hue.update()
        for o,*_ in self.widgets:
            if isinstance(o,Btn) and o.style=='zone':o.update()
        self.update()
    def title(self,d):
        if d.get('other'):return d['name'] or tr('Неизвестная мышь')
        if d.get('photo') and ('receiver' in d['name'].lower() or d['name'].lower() in ('logitech usb mouse','logitech mouse','logitech usb optical mouse')):
            return d['photo']['name']
        t=d['name'].replace('Logitech ','').replace(' Gaming Mouse','').replace('Gaming Mouse ','').replace(' Mouse','')
        return (t.strip() or d['name']).upper()
    def resizeEvent(self,e):
        if getattr(self,'cover',None):self.cover.hide()
        self.place()
        if getattr(self,'intro',None) is not None:self.intro.setGeometry(self.rect())
    def closeEvent(self,e):
        if self.testStop:self.testStop.set()
        if self.busy:e.ignore();return
        if getattr(self,'polling',False):
            e.ignore();QTimer.singleShot(100,self.close);return
        if not self.discard():e.ignore();return
        if self.drafts and not self.prompt(tr('Черновики'),tr('Удалить правки для отключённых устройств и выйти?')):e.ignore()
    def event(self,e):
        if e.type()==QEvent.Type.KeyPress:
            if self.testStop and e.key()==Qt.Key.Key_Escape:self.testStop.set();return True
            if self.busy:return True
            if self.page in (3,4) and e.key()==Qt.Key.Key_Escape:self.setpage(0,2);return True
            self.keyboard=True
            if e.key()==Qt.Key.Key_Escape and self.page==5:self.setpage(2);return True
            if e.key()==Qt.Key.Key_Escape and self.device:self.cancel();return True
            if e.key()==Qt.Key.Key_F5:self.reload();return True
            if e.matches(QKeySequence.StandardKey.Save) and self.device and not self.cap.get('readonly'):self.store_profile();return True
            if e.key()==Qt.Key.Key_Return and e.modifiers()&Qt.KeyboardModifier.ControlModifier and self.page in (0,3,4):self.apply();return True
        if e.type()==QEvent.Type.MouseButtonPress:self.keyboard=False
        return super().event(e)
    def refreshTiming(self,*unused):
        screen=self.screen()
        if screen is not self.observedScreen:
            if self.observedScreen:
                try:self.observedScreen.refreshRateChanged.disconnect(self.refreshTiming)
                except (RuntimeError,TypeError):pass
            self.observedScreen=screen
            screen.refreshRateChanged.connect(self.refreshTiming)
        hz=screen.refreshRate() or 60
        # Snow moves slowly. Choose a divisor of the display rate close to 30 Hz.
        self.snowTimer.setInterval(round(1000*max(1,round(hz/30))/max(30,hz)))
        if self.anim.isActive():self.anim.setInterval(frameMs(self,60))
        if getattr(self,'intro',None):self.intro.timer.setInterval(frameMs(self,120))
    def syncSnow(self):
        if self.liveEffect and self.isVisible() and not self.isMinimized():
            if not self.anim.isActive():self.anim.start(frameMs(self,60))
        else:self.anim.stop()
        if self.conf.get('menu_snow',True) and self.isVisible() and not self.isMinimized():
            if not self.snowTimer.isActive():self.snowTimer.start()
        else:self.snowTimer.stop()
    def showEvent(self,event):
        super().showEvent(event)
        if not self.observedScreen:self.windowHandle().screenChanged.connect(self.refreshTiming)
        self.refreshTiming()
        self.syncSnow()
    def hideEvent(self,event):
        self.snowTimer.stop();self.anim.stop()
        super().hideEvent(event)
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.WindowStateChange and hasattr(self,'snowTimer'):self.syncSnow()
    def advanceSnow(self):
        if getattr(self,'intro',None) and not self.intro.blending:return
        y=math.ceil(98*self.s)
        self.update(0,y,int(self.stageWidth),self.height()-y)
    def drawSnow(self,p,w,h,t):
        p.save()
        p.setClipRect(rect(0,0,w,h))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        wind=6*t+12*math.sin(.53*t)
        for u,v,d,r,alpha,speed,phase,sway,spin,crystal,texture in self.snowSprites:
            angle=sway*.65*t+phase
            x=(u*(w+72)+d*(wind+26*math.sin(angle)))%(w+72)-36
            y=(v*(h+72)+.41*speed*t+3*d*math.sin(1.7*angle))%(h+72)-36
            fade=min(1.,max(0.,min(x,w-x,y,h-y)/54))
            if x<515 and y<166:fade*=max(.08,min(1.,max((x-405)/110,(y-101)/65)))
            # Keep interactive labels clear as the particles pass behind them.
            offset=self.cy/self.s
            dx=abs(x-w*.5)
            # The cached device is opaque. Keep flakes clear of its silhouette.
            safe=170 if self.device and self.cap['direct'] else 360
            fade*=min(1.,max(0.,(dx-safe)/56))
            if dx<220:
                fade*=max(.05,min(1.,(abs(y-offset-839)-24)/36))
            if self.selectZone and not self.led['sync']:
                gap=max(abs(dx-248)-62,abs(y-offset-582)-21)
                middle=max(dx-62,abs(y-offset-783)-21)
                fade*=max(.04,min(1.,min(gap,middle)/24))
            if fade<=0:continue
            p.save()
            p.translate(x,y)
            p.setOpacity(alpha*fade*(.63+.10*math.sin(angle)))
            if crystal:p.rotate(phase*57+spin*t*.56)
            size=r*(1.12 if crystal else 1.24)
            p.drawPixmap(rect(-size,-size,2*size,2*size),texture,rect(0,0,64,64))
            p.restore()
        p.restore()
    def previewLayer(self,p,stage,h,top):
        s=self.s
        dpr=self.devicePixelRatioF()
        key=(self.width(),self.height(),dpr,self.hoverZone,self.hoverButton,self.zone,
             tuple(i for i,b in self.targets.items() if b.underMouse()),
             None if self.liveEffect else tuple(c.rgba() for c in self.colors()))
        dynamic=self.liveEffect
        if not self.previewCache or self.previewCache[0]!=key:
            pix=QPixmap(math.ceil(self.stageWidth*dpr),math.ceil(self.height()*dpr))
            pix.setDevicePixelRatio(dpr)
            b=QPainter(pix)
            b.setRenderHint(QPainter.RenderHint.Antialiasing)
            b.scale(s,s)
            b.translate(stage/2,(h+98)/2)
            b.scale(stage/2,(h-98)/2)
            g=QRadialGradient(0,0,1.08)
            for pos,col in ((0,'#2A2D35'),(.50,'#17181D'),(1,'#060608')):
                g.setColorAt(pos,QColor(col))
            b.fillRect(rect(-1.1,-1.4,2.2,2.8),g)
            b.resetTransform()
            grain(b,self.rect())
            if not dynamic:
                b.scale(s,s);b.translate(stage*.05,top+94);b.scale(.9,.9)
                self.render_mouse(b,stage)
            b.end()
            self.previewCache=(key,pix)
        p.save();p.resetTransform()
        p.setClipRect(rect(0,98*s,self.stageWidth,self.height()-98*s))
        p.drawPixmap(0,0,self.previewCache[1]);p.restore()
        if dynamic:
            p.save();p.translate(stage*.05,top+94);p.scale(.9,.9)
            self.render_mouse(p,stage);p.restore()

    def previewPoint(self,pos):
        return ((pos.x()-self.stageWidth/2)/(self.s*.9),
                ((pos.y()-self.cy)/self.s-94)/.9)
    def repaintMouse(self):
        if self.isVisible() and not self.isMinimized():
            self.update(0,int(self.cy+510*self.s),math.ceil(self.stageWidth),round(self.s*407))
    def hitZone(self,pos):
        if not self.selectZone or not self.led:return -1
        x,y=self.previewPoint(pos)
        if not self.led['sync']:
            for i,(u,v) in enumerate([(-276,651),(0,874),(276,651)]):
                if abs(x-u)<67 and abs(y-v)<23:return i
        if abs(x)<62 and 676<y<798:return 1
        if 608<y<863 and abs(x)<185 and (abs(x)>90 or y>785):
            return 0 if x<-60 else (2 if x>60 else 1)
        return -1
    def mousePressEvent(self,e):
        if self.busy or e.button()!=Qt.MouseButton.LeftButton:return
        i=self.hitButton(e.position())
        if i>=0:
            b=self.targets[i]
            if b.isEnabled():b.click()
            else:self.message(b.toolTip())
            return
        z=self.hitZone(e.position())
        if z>=0:self.selectZone(z)
        elif e.position().y()<self.s*97:self.windowHandle().startSystemMove()
    def hitButton(self,pos):
        x,y=self.previewPoint(pos)
        for i in self.targets:
            a,b,u,v=BUTTON_POINTS[i]
            if math.hypot(u-x,v-y)<28 or math.hypot(a-x,b-y)<30:return i
        return -1
    def mouseMoveEvent(self,e):
        i=self.hitButton(e.position())
        if i!=self.hoverButton:
            self.hoverButton=i
            if i>=0:self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:self.unsetCursor()
            self.update()
        z=self.hitZone(e.position())
        if z!=self.hoverZone:
            self.hoverZone=z;self.repaintMouse()
            if z>=0:self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:self.unsetCursor()
    def leaveEvent(self,e):
        self.hoverZone=-1;self.hoverButton=-1;self.unsetCursor();self.update()
    def mouseDoubleClickEvent(self,e):
        if e.position().y()<self.s*97:
            if self.isMaximized():self.showNormal()
            else:self.showMaximized()
    def colors(self):
        if not self.led:return [QColor(A)]*3
        L=hw.effective(self.led,self.data['dpi']);v=L['brightness']/100
        t=time.monotonic()*1000/L['period'] if self.conf.get('animate',True) else .25
        m=L['mode']
        if m==1:return [QColor(*rgb) for rgb in hw.static_colors(L,self.testMask)]
        if m==0:v=0
        if m==10:
            pulse=.53-.47*math.cos(2*math.pi*t)
            return [QColor(*(round(x*pulse) for x in col)) for col in hw.static_colors(L)]
        if m in (3,4,14,-1):
            delta={3:0,4:.145,14:.26,-1:.18}[m]*(-1 if L['reverse'] else 1)
            return [QColor.fromHsvF((t+i*delta)%1,.76,v if m!=-1 else 1) for i in range(3)]
        cols=L['colors'] if m==1 else [L['colors'][0]]*3
        return [QColor.fromRgbF(*(x*v for x in QColor(c).getRgbF()[:3])) for c in cols]
    def render_mouse(self,p,w):
        if not self.device or not self.cap['direct']:
            self.generic_mouse(p,w);return
        cs=self.colors()
        cx=w*.5
        p.save();p.translate(cx,0)

        p.setPen(Qt.PenStyle.NoPen)
        for x,y,rx,ry,c in [(4,585,286,377,'#88020408'),(0,787,190,115,'#73000103')]:
            p.save();p.translate(x,y);p.scale(rx,ry)
            g=QRadialGradient(0,0,1);g.setColorAt(.25,QColor(c));g.setColorAt(1,QColor(0,0,0,0))
            p.setBrush(g);p.drawEllipse(QPointF(0,0),1,1);p.restore()
        p.save();p.translate(-1254*.379,138);p.scale(.379,.379)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        factor=max(.1,p.deviceTransform().m11())
        width=round(self.mouse.width()*factor)
        if self.mouseCache is None or self.mouseCache.width()!=width:
            self.mouseCache=self.mouse.scaledToWidth(width,Qt.TransformationMode.SmoothTransformation)
        p.drawPixmap(self.mouse.rect(),self.mouseCache)
        if self.led and self.cap['modes']:
            lights=[]
            for col in cs:
                power=col.valueF()
                if power<.005:lights.append(QColor('#393B3C'))
                else:lights.append(QColor.fromHsvF(max(0,col.hsvHueF()),col.hsvSaturationF(),power))
            def gradient(colors):
                g=QLinearGradient(898,0,1612,0)
                if self.led['mode']==1 and not self.led['sync']:
                    for x,i in [(0,0),(.26,0),(.37,1),(.63,1),(.74,2),(1,2)]:g.setColorAt(x,colors[i])
                else:
                    for j,c in enumerate(colors):g.setColorAt(j/2,c)
                return g
            path=QPainterPath(QPointF(850,1336))
            path.cubicTo(889,1650,1022,1865,1257,1865)
            path.cubicTo(1489,1865,1627,1650,1664,1336)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for thick,alpha in [(105,.038),(70,.064),(43,.13),(24,.32),(13,1)]:
                p.setOpacity(alpha);p.setPen(QPen(QBrush(gradient(lights if thick==13 else cs)),thick,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap));p.drawPath(path)
            p.setOpacity(1)
            logo=QPainterPath(QPointF(1256,1562))
            logo.cubicTo(1122,1563,1121,1729,1258,1730)
            logo.lineTo(1258,1694);logo.cubicTo(1184,1690,1183,1606,1256,1603)
            logo.closeSubpath()
            logo.moveTo(1254,1633);logo.lineTo(1344,1630);logo.lineTo(1344,1706);logo.lineTo(1301,1707)
            logo.lineTo(1301,1670);logo.lineTo(1254,1671);logo.closeSubpath()
            p.setPen(pen('#171819',10));p.setBrush(QColor('#171819'));p.drawPath(logo)
            for size,alpha in [(51,.036),(32,.078),(14,.14),(1,1)]:
                p.setOpacity(alpha);p.setPen(QPen(cs[1] if size!=1 else lights[1],size,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin));p.setBrush(lights[1]);p.drawPath(logo)
            p.setOpacity(1)
        p.restore()
        if self.device and self.page==0 and self.tab==1 and self.cap['direct']:
            for i in self.targets:
                x,y,x2,y2=BUTTON_POINTS[i]
                highlight=self.hoverButton==i or self.targets[i].underMouse()
                line(p,x,y,x2,y2,A if highlight else '#90C6D9',1.6);circle(p,x,y,4,A)
                circle(p,x2,y2,18,A if highlight else '#151B20',A,1.7)
                txt(p,rect(x2-16,y2-17,32,34),str(i+1),17,600,'#101923' if highlight else FG,Qt.AlignmentFlag.AlignCenter)
        if self.selectZone and not self.led['sync']:
            for n,(x,y) in enumerate([(-276,651),(0,874),(276,651)]):
                active=n==self.zone or n==self.hoverZone
                col=A if active else '#89949F'
                sign=1 if x>0 else -1
                px,py=(sign*141,705) if x else (0,844)
                edge=x-sign*65 if x else 0
                line(p,px,py,edge,y if x else y-15,col,1.35)
                circle(p,px,py,4.0,cs[n],col,1.5)
                circle(p,x-47,y,6,cs[n],'#A1AAB4',.9)
                txt(p,rect(x-34,y-18,104,36),[tr('Левая'),tr('Центр'),tr('Правая')][n],18,600 if active else 500,FG if active else MUT)
        if self.hoverZone>=0 and self.selectZone:
            z=self.hoverZone
            x,y=[(-137,724),(0,844),(137,724)][z]
            circle(p,x,y,10,cs[z],FG,2.4)
        p.restore()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.TextAntialiasing)
        s=self.s;w=self.width()/s;h=self.height()/s;top=self.cy/s
        stage=w-548
        p.scale(s,s)
        if e.rect().top()<98*s or e.rect().right()>=self.stageWidth-1:
            p.fillRect(rect(0,0,w,h),QColor('#0A0A0C'))
            p.save();p.translate(46,33);p.scale(.42,.42)
            polygon(p,[(0,73),(27,0),(41,0),(59,34),(93,0),(114,0),(93,61),(69,73),(85,30),(53,61),(34,27),(22,62)],grad(0,0,0,73,'#F1FAFF',A))
            p.translate(-7,-28);winterMark(p)
            p.restore()
            txt(p,rect(108,0,250,96),'Micaform',29,700)
            line(p,44,96,w-44,96,'#22242A',1)
            marker=self.markers.get('nav')
            if marker is not None:
                span=QFontMetricsF(font(19,600)).horizontalAdvance((tr('Сенсор'),tr('Кнопки'),tr('Подсветка'))[self.tab])
                box(p,rect(w/2+marker-span/2,92,span,3),A,None,1.5)
        if e.rect().bottom()>=98*s and e.rect().left()<self.stageWidth:
            self.previewLayer(p,stage,h,top)
            if self.conf.get('menu_snow',True):
                p.save();p.translate(0,98);self.drawSnow(p,stage,h-98,self.snowClock.elapsed()/1000);p.restore()
        p.save();p.translate(0,top)
        if self.status or self.busy or self.diff():
            msg=self.status or (tr('Подключение…') if self.busy else tr('Изменения не применены'))
            txt(p,rect(12,969,stage-24,38),msg,16,500,A if self.status else MUT,Qt.AlignmentFlag.AlignCenter)
        if e.rect().right() < self.right-12*s:
            p.restore();p.end();return
        p.translate(w-531,0)
        box(p,rect(-11,119,516,879),'#16181D','#292C32',34)
        txt(p,rect(42,143,411,58),self.heading,31,700)
        if self.dbar is not None:
            fraction=self.dbar.value()/max(1,self.dbar.maximum())
            for i in range(41):
                x=53+i*9.7
                line(p,x,373,x,361 if i%5==0 else 368,A if i/40<=fraction else '#535964',1.25)
        if self.page==0 and self.tab==2 and self.device:
            if self.zoneY:
                box(p,rect(42,self.zoneY,410,54),'#0D0E11',None,16)
                marker=self.markers.get('zone')
                if marker is not None:
                    span=402/(self.cap['zones']+1)
                    box(p,rect(marker-span/2+1,self.zoneY+5,span-2,44),'#343B45',None,12)
            if self.led['mode'] in (3,14):
                g=QLinearGradient(42,0,452,0)
                for i in range(7):g.setColorAt(i/6,QColor.fromHsvF(i/6,.7,.98))
                box(p,rect(42,540,410,44),g,None,12)
        if self.device and self.page==0 and self.tab==2 and not self.cap['modes']:
            amber=self.cap.get('readonly') and not self.cap.get('no_rgb')
            hue='#F9BC6B' if amber else '#A6B2C0'
            circle(p,82,272,40,'#3A3025' if amber else '#2E353D')
            glyph(p,'mouse' if amber else 'light',82,272,hue,1.48)
            if amber:
                circle(p,101,288,11,hue)
                txt(p,rect(90,277,22,22),'!',16,800,'#30251D',Qt.AlignmentFlag.AlignCenter)
            else:
                line(p,65,255,99,289,'#2E353D',8);line(p,65,255,99,289,hue,3)
            line(p,42,546,452,546,'#363B41',1.3)
        if self.page==1 and self.device:
            for y in (454,677):line(p,42,y,452,y,'#383F46',1.2)
            circle(p,360,714,4,GREEN)
        if self.page==4 and self.device:
            for i,c in enumerate(self.colors()):
                circle(p,52+i*140,436,9,c,'#89939B',1)
        for y,t,x,W,H,z,b,c,align in self.texts:txt(p,rect(x,y,W,H),t,z,b,c,align)
        if self.page in (0,3,4) and self.device:
            if self.tab!=2 or self.cap['modes']:line(p,42,882,452,882,'#393D42',1.3)

        p.restore();p.end()
class LaunchScreen(QWidget):
    """Cover the manual launch in the same native window, including on Wayland."""
    DURATION=4800
    BLEND=4080
    def __init__(self,window):
        super().__init__(window)
        window.intro=self
        self.setGeometry(window.rect())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.clock=QElapsedTimer()
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.backdrop=None
        self.flakes=self.make_snow()
        self.done=False
        self.blending=False
        self.show()
        self.raise_()
        self.setFocus()
    def showEvent(self,event):
        super().showEvent(event)
        if not self.clock.isValid():
            self.clock.start()
            self.timer.start(frameMs(self,120))
    def resizeEvent(self,event):
        self.backdrop=None
        super().resizeEvent(event)
    def advance(self):
        elapsed=self.clock.elapsed()
        if elapsed>=self.DURATION:
            self.finish()
        else:
            if elapsed>=self.BLEND and not self.blending:
                self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent,False)
                self.blending=True
            self.update()
    def finish(self):
        if self.done:return
        self.done=True
        self.timer.stop()
        w=self.parentWidget()
        w.intro=None
        self.hide()
        w.setFocus()
        w.update()
        self.deleteLater()
    def event(self,event):
        if event.type()==QEvent.Type.KeyPress:
            if event.key()==Qt.Key.Key_Escape:self.finish()
            return True
        if event.type() in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonDblClick,QEvent.Type.Wheel):
            return True
        return super().event(event)
    def factor(self):
        return min(1.48,max(.88,min(self.width()/1130,self.height()/745)))
    @staticmethod
    def ease(t):
        t=max(0.,min(1.,t))
        return t*t*t*(t*(t*6-15)+10)
    @staticmethod
    def haze(p,x,y,rx,ry,rgb,alpha):
        p.save();p.translate(x,y);p.scale(rx,ry)
        g=QRadialGradient(0,0,1)
        for pos,strength in ((0,1),(.26,.73),(.54,.30),(.8,.055),(1,0)):
            c=QColor(rgb);c.setAlphaF(alpha*strength);g.setColorAt(pos,c)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(g);p.drawEllipse(rect(-1,-1,2,2))
        p.restore()
    @staticmethod
    def make_snow():
        # Cache translucent, slightly irregular ice crystals at high resolution.
        # Motion is sampled from elapsed time so a delayed frame never stalls a flake.
        import random
        rng=random.Random(2437)
        sprites=[]
        for kind in range(5):
            pix=QPixmap(64,64)
            pix.fill(Qt.GlobalColor.transparent)
            p=QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(32,32)
            g=QRadialGradient(0,0,31)
            soft=kind==0
            for pos,alpha in ((0,245),(.17,193),(.38,105),(.65,32),(1,0)):
                g.setColorAt(pos,QColor(206,233,255,alpha if soft else alpha//2))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(rect(-31,-31,62,62))
            if not soft:
                for arm in range(6):
                    length=rng.uniform(17,22)
                    p.setPen(pen('#DDF2FF',3.3 if kind==1 else 2.4))
                    p.drawLine(QPointF(0,0),QPointF(0,-length))
                    for side in (-1,1):
                        for branch in range(1 if kind<3 else 2):
                            y=length*(.53-.25*branch)
                            size=length*(.26-.04*branch)
                            p.drawLine(QPointF(0,-y),QPointF(side*size,-y-size))
                    p.rotate(60)
            p.end()
            sprites.append(pix)
        flakes=[]
        for count,lo,hi in ((145,.08,.37),(72,.38,.77),(17,.78,1.)):
            for _ in range(count):
                depth=rng.uniform(lo,hi)
                near=depth>.78
                crystal=depth>.46 and rng.random()<(.32 if near else .55)
                radius=(rng.uniform(5.5,10) if crystal else
                        rng.uniform(8,19) if near else 1.4+depth*rng.uniform(3.2,6.8))
                alpha=(rng.uniform(.24,.57) if crystal else
                       rng.uniform(.09,.26) if near else rng.uniform(.22,.68))
                flakes.append((rng.random(),rng.random(),depth,radius,alpha,
                    17+depth**1.5*rng.uniform(75,145),rng.random()*math.tau,
                    rng.uniform(.72,1.44),rng.uniform(-28,28),
                    crystal,sprites[rng.randint(1,4) if crystal else 0]))
        return flakes

    def snowfall(self,p,elapsed):
        opacity=self.ease(elapsed/780)*(1-self.ease((elapsed-3490)/900))
        if opacity<=0:return
        t=elapsed/1000
        scale=self.factor()
        w,h=self.width(),self.height()
        gust=math.sin(.92*t)*18+10*t
        p.save()
        for u,v,depth,r,alpha,speed,phase,sway,spin,crystal,texture in self.flakes:
            angle=sway*t+phase
            x=(u*(w+96)+scale*depth*(gust+23*math.sin(angle)))%(w+96)-48
            y=(v*(h+96)+scale*(speed*t+4*depth*math.sin(1.7*angle)))%(h+96)-48
            if x < -30 or x>w+30 or y < -30 or y>h+30:continue
            # Keep the mark and the loading rail legible at every window size.
            distance=((x-w*.5)/(164*scale))**2+((y-h*.5)/(127*scale))**2
            strength=opacity*alpha*min(1,.08+.63*distance)*(.88+.12*math.cos(1.9*angle))
            p.setOpacity(strength)
            size=r*scale
            p.save()
            p.translate(x,y)
            if crystal:
                p.rotate(phase*57.3+spin*t+10*math.sin(angle))
                p.scale(.74+.26*math.sin(angle),1)
            p.drawPixmap(QRectF(-size,-size,2*size,2*size),texture,QRectF(0,0,64,64))
            p.restore()
        p.restore()

    def background(self):
        dpr=self.devicePixelRatioF()
        if self.backdrop is not None and self.backdrop.devicePixelRatio()==dpr:return self.backdrop
        pix=QPixmap(math.ceil(self.width()*dpr),math.ceil(self.height()*dpr))
        pix.setDevicePixelRatio(dpr);pix.fill(QColor('#07080B'))
        p=QPainter(pix);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height()
        p.fillRect(self.rect(),grad(0,0,0,h,'#09090A','#060607','#030304'))
        self.haze(p,w*.5,h*.47,w*.54,h*.70,'#66666B',.075)
        self.haze(p,w*.5,h*1.07,w*.49,h*.46,'#4C4C50',.04)
        grain(p,self.rect())
        p.end()
        self.backdrop=pix
        return pix
    def draw(self,p,elapsed):
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        # One continuous scene. The native KDE window and its position never change.
        blend=self.ease((elapsed-self.BLEND)/(self.DURATION-self.BLEND))
        p.setOpacity(1-blend)
        p.drawPixmap(0,0,self.background())
        self.snowfall(p,elapsed)
        intro=self.ease(elapsed/640)
        exit_phase=self.ease((elapsed-3870)/815)
        t=max(0.,min(1.,elapsed/4520))
        wave=.5-.5*math.cos(3*math.pi*t)
        p.translate(self.width()/2,self.height()/2)
        scale=self.factor()
        p.scale(scale,scale)
        p.translate(-284,-188)
        p.setOpacity((1-exit_phase)*intro)
        p.save();p.translate(284,151+9*(1-intro)-10*exit_phase)
        factor=1.19*(.92+.08*intro+.047*exit_phase);p.scale(factor,factor)
        self.haze(p,0,0,118,92,'#ECEEF3',.04+.012*wave)
        self.haze(p,0,0,75,56,'#DAE1ED',.055)
        # Micaform M with a travelling pearlescent highlight.
        p.translate(-64.5,-63)
        path=QPainterPath()
        path.moveTo(7,101)
        for x,y in [(34,28),(48,28),(66,62),(100,28),(121,28),(100,89),(76,101),(92,58),(60,89),(41,55),(29,90)]:path.lineTo(x,y)
        path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        tone=QLinearGradient(36,20,85,104)
        for pos,c in [(0,'#FFFFFF'),(.33,'#E7F9FF'),(.68,'#B0E4FF'),(1,'#ABCBE4')]:tone.setColorAt(pos,QColor(c))
        p.fillPath(path,tone)
        p.save();p.setClipPath(path)
        polygon(p,[(7,101),(34,28),(41,55),(29,90)],grad(41,36,23,98,'#A8E7FF','#7393B1'))
        polygon(p,[(76,101),(92,58),(121,28),(100,89)],grad(112,29,79,98,'#CAF3FF','#879DBA'))
        sweep=-45+225*self.ease((elapsed-550)/2750)
        sheen=QLinearGradient(sweep-25,52,sweep+25,68)
        for pos,a in [(0,0),(.5,68),(1,0)]:sheen.setColorAt(pos,QColor(255,251,255,a))
        p.fillPath(path,sheen)
        p.restore()
        p.setPen(QPen(QColor(226,249,255,124),.68,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(path)
        winterMark(p)
        p.restore()
        # A continuously moving capsule, independent of hardware progress.
        p.setOpacity((1-self.ease((elapsed-4020)/590))*self.ease((elapsed-160)/530))
        rail=rect(160,252,248,6)
        box(p,rail,'#27282C',None,3)
        width=59+22*math.sin(3*math.pi*t)**2
        x=rail.left()+(rail.width()-width)*wave
        self.haze(p,x+width/2,255,width*.94,18,'#A9B2C7',.22)
        self.haze(p,x+width/2,255,width*.72,9,'#BAC5DE',.27)
        bar=grad(x,255,x+width,255,'#879DBA','#D5E4F7','#ECFCFF','#A3E1FF','#849EB7')
        box(p,rect(x,252,width,6),bar,None,3)
    def paintEvent(self,event):
        p=QPainter(self)
        try:self.draw(p,self.clock.elapsed() if self.clock.isValid() else 0)
        finally:p.end()

def main():
    if '--restore' in sys.argv:return
    app=QApplication(sys.argv);app.setApplicationName('Micaform');app.setDesktopFileName('micaform')
    app.setStyle('Fusion');app.setFont(font(15))
    QLocale.setDefault(QLocale(i18n.LANG))
    translator=QTranslator(app)
    if translator.load('qtbase_'+i18n.LANG,QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    pal=QPalette()
    for role,c in [('Window','#1E2226'),('WindowText',FG),('Base','#17191D'),('Text',FG),('Button','#30363C'),('ButtonText',FG),('Highlight',A),('HighlightedText','#081921'),('ToolTipBase','#252A30'),('ToolTipText',FG)]:
        pal.setColor(getattr(QPalette.ColorRole,role),QColor(c))
    app.setPalette(pal)
    bus=QDBusConnection.sessionBus()
    service='org.nexusmouse.Control'
    if bus.isConnected() and not bus.registerService(service):
        if bus.interface().isServiceRegistered(service).value():
            bus.call(QDBusMessage.createMethodCall(service,'/Window',service,'Present'))
            return
    w=Window()
    class Presenter(QObject):
        @Slot()
        def Present(self):
            if w.isMinimized():w.showNormal()
            w.raise_();w.activateWindow()
    presenter=Presenter(w)
    if bus.isConnected():bus.registerObject('/Window',service,presenter,QDBusConnection.RegisterOption.ExportAllSlots)
    splash=LaunchScreen(w)
    w.show()
    app.aboutToQuit.connect(w.deleteLater)
    sys.exit(app.exec())
if __name__=='__main__':main()
