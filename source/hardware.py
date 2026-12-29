"""Micaform: native G102/G203 LIGHTSYNC control and ratbagd D-Bus adapter."""
from i18n import tr
from pathlib import Path
import binascii, fcntl, os, select, time, struct, hashlib, re, dbus
from copy import deepcopy

BASE='org.freedesktop.ratbag1'
ROOT='/org/freedesktop/ratbag1'
SYS=Path('/sys/class/hidraw')
EFFECTS={1:tr('Постоянный'),10:tr('Дыхание'),3:tr('Цикл цветов'),4:tr('Цветовая волна'),14:tr('Перелив'),0:tr('Выключено'),-1:tr('Режим мыши')}
RGB={'mode':1,'colors':['#000000']*3,'brightness':100,'period':5000,'reverse':False,'sync':True}
RMODES={0:0,1:1,2:3,3:10}
SPECIAL=1<<30
KEYS={(1,1):tr('Левая кнопка'),(1,2):tr('Правая кнопка'),(1,3):tr('Средняя кнопка'),(1,4):tr('Назад'),(1,5):tr('Вперёд'),
      (2,SPECIAL+7):tr('Смена DPI по кругу'),(2,SPECIAL+9):tr('Увеличить DPI'),(2,SPECIAL+10):tr('Уменьшить DPI'),
      (2,SPECIAL+11):tr('Удерживать DPI Shift'),(2,SPECIAL+12):tr('Исходный DPI'),(0,0):tr('Без действия')}
for i,c in enumerate('1234567890',2): KEYS[3,i]=tr('Клавиша ')+c
for start,row in [(16,'QWERTYUIOP'),(30,'ASDFGHJKL'),(44,'ZXCVBNM')]:
    for i,c in enumerate(row,start): KEYS[3,i]=tr('Клавиша ')+c
for i in range(12): KEYS[3,59+i if i<10 else 87+i-10]='F'+str(i+1)
for i,n in [(1,'Esc'),(57,tr('Пробел')),(28,'Enter'),(15,'Tab'),(42,'Shift'),(29,'Ctrl'),(56,'Alt'),(14,'Backspace'),(111,'Delete')]: KEYS[3,i]=n

def static_colors(L,mask=None):
    """Use one RGB multiplier per LED. A zero channel must always stay zero."""
    split=L['mode']==1 and not L['sync']
    gains=L.get('zone_levels',[100]*3) if split else [100]*3
    balance=L.get('balance',[100]*3)
    gamma=L.get('gamma',100)/100
    trim=L.get('white_trim',0)/100 if split else 0
    out=[]
    for i in range(3):
        raw=bytes.fromhex(L['colors'][i if split else 0][1:])
        # Remove only the shared white component. Pure primaries are unaffected.
        white=min(raw)*trim
        scale=L['brightness']*gains[i]/10000
        out.append(bytes(min(255,int(255*((v-white)/255)**gamma*scale*gain/100+.500000001))
                         for v,gain in zip(raw,balance)))
    # Attenuate neighbours after clipping and calibration. Maintain their hue.
    if split and L.get('attenuation',0):
        k=(1-L['attenuation']/100)**2
        for i,col in enumerate(out):
            if i!=L.get('focus',1):out[i]=bytes(round(x*k) for x in col)
    if split and mask is not None:
        out=[col if mask & (1<<i) else bytes(3) for i,col in enumerate(out)]
    return out

def hid_info(path):
    u=dict(e.split('=',1) for e in (path/'device/uevent').read_text().splitlines() if '=' in e)
    return u.get('HID_ID',''),u.get('HID_PHYS','').split('/input')[0],u.get('HID_UNIQ',''),u.get('HID_NAME','')

def links():
    result={}
    for path in SYS.glob('hidraw*'):
        try:
            vid,port,uid,name=hid_info(path)
            if vid!='0003:0000046D:0000C092': continue
            desc=(path/'device/report_descriptor').read_bytes()
            if b'\x85\x11' in desc and b'\x06\x00\xff' in desc:
                result[port]=(path.name,uid,name,str(path.resolve()))
        except OSError: pass
    return result

def ident(s): return hashlib.sha256(s.encode()).hexdigest()[:20]
def word(n): return struct.pack('>H',n)
def num(b): return int.from_bytes(b,'big')

ERASED=b'\xff'*255
def checksum(buf):
    return bytes(buf[:-2])+word(binascii.crc_hqx(buf[:-2],0xffff))

# Linux input key numbers -> USB HID keyboard page.
USAGE={1:41,57:44,28:40,15:43,14:42,111:76,87:68,88:69}
USAGE.update({n:n+28 for n in range(2,12)})
USAGE.update({n:n-1 for n in range(59,69)})
for start,row in [(16,'QWERTYUIOP'),(30,'ASDFGHJKL'),(44,'ZXCVBNM')]:
    USAGE.update({start+i:ord(c)-61 for i,c in enumerate(row)})
BINDINGS={(0,0):b'\xff'*4}
BINDINGS.update({(1,i):b'\x80\x01'+word(1<<(i-1)) for i in range(1,6)})
BINDINGS.update({(2,SPECIAL+k):bytes([144,v,255,255]) for k,v in {7:5,9:3,10:4,11:7,12:6}.items()})
BINDINGS.update({(3,k):bytes([128,2,0,v]) for k,v in USAGE.items()})
BINDINGS.update({(3,k):bytes([128,2,v,0]) for k,v in [(29,1),(42,2),(56,4)]})
DECODE={v:list(k) for k,v in BINDINGS.items()}

def unpack_profile(src):
    buttons=[]
    for i in range(32,56,4):
        b=bytes(src[i:i+4])
        if b[0]==144:b=b[:2]+b'\xff\xff'
        buttons.append(list(DECODE.get(b,(-1,num(b)))))
    return dict(buttons=buttons,steps=list(struct.unpack('<5H',src[3:13])),hz=1000//src[0])

class Link:
    def __init__(self,node,expected):
        self.node=node
        self.expected=expected
        self.fd=None
        self.sw=8
    def __enter__(self):
        path=SYS/self.node
        self.fd=os.open('/dev/'+self.node,os.O_RDWR|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            for attempt in range(14):
                try:
                    fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if attempt==13:raise IOError(tr('G102 занята. Повторите попытку.'))
                    time.sleep(.045)
            if str(path.resolve())!=self.expected or hid_info(path)[0]!='0003:0000046D:0000C092':
                raise RuntimeError(tr('Мышь переподключена. Обновите список.'))
        except Exception:
            self.__exit__()
            raise
        return self
    def __exit__(self,*args):
        if self.fd is not None: os.close(self.fd)
        self.fd=None
    def cmd(self,feature,fn,b=b''):
        if len(b)>16: raise ValueError(tr('Размер HID++'))
        for attempt in range(4):
            self.sw=self.sw%15+1
            header=bytes((feature,fn*16+self.sw))
            msg=(b'\x11\xff'+header+b).ljust(20,b'\0')
            if os.write(self.fd,msg)!=20: raise IOError(tr('Неполная команда USB'))
            until=time.monotonic()+.55
            while time.monotonic()<until:
                if not select.select([self.fd],[],[],max(0,until-time.monotonic()))[0]: break
                rep=os.read(self.fd,64)
                if not rep: raise IOError(tr('Мышь отключена'))
                if rep[:2] not in (b'\x11\xff',b'\x10\xff'): continue
                if rep[2:4]==header: return rep[4:]
                if rep[2]==255 and rep[3:5]==header:
                    if rep[5]==8 and attempt<3:
                        time.sleep(.025*(attempt+1))
                        break
                    raise IOError(tr('Мышь отклонила команду HID++ {:02X}/{:X} (код {:02X})').format(feature, fn, rep[5]))
            else: raise TimeoutError(tr('Нет ответа от мыши'))
            if time.monotonic()>=until: raise TimeoutError(tr('Нет ответа по USB. Переподключите мышь.'))
        raise IOError(tr('Мышь занята'))
    def feature(self,n):
        return self.cmd(0,0,word(n))[0]
    def sensor(self):
        return num(self.cmd(self.feature(0x2201),2,b'\0')[1:3])
    def hz(self):
        return round(1000/self.cmd(self.feature(0x8060),1)[0])
    def capabilities(self):
        idx=self.feature(0x8071)
        if not idx: raise IOError(tr('RGB Effects не найден'))
        count=self.cmd(idx,0,b'\0\xff\0')[4]
        self.modes={num(self.cmd(idx,0,bytes([0,n,0]))[2:4]):n for n in range(min(count,24))}
        k=self.feature(0x8081)
        self.zones=3 if k and self.cmd(k,0)[2]&14==14 else 1
        self.rgb=idx
        self.perkey=k
        return self.modes
    def zone_frame(self,colors,individual=False,method='legacy'):
        if self.zones!=3 or not self.perkey or len(colors)!=3 or any(len(c)!=3 for c in colors):
            raise IOError(tr('Мышь не сообщила три независимые зоны LIGHTSYNC'))
        items=[bytes((n,))+rgb for n,rgb in enumerate(colors,1)]
        def stage(route):
            if route=='echo':
                # 8081/6 on C092 echoes RGB and the ID that accepted it.
                for item in items:
                    data=item[1:]+item[:1]
                    reply=self.cmd(self.perkey,6,data+b'\xff'*12)
                    if reply[:4]!=data:raise IOError(tr('Не совпал ответ RGB зоны ')+str(item[0]))
            elif route=='ranges':
                data=b''.join(x[:1]+x for x in items)+b'\xff'
                if self.cmd(self.perkey,5,data)[:3]!=b'\1\2\3':
                    raise IOError(tr('Не подтверждены три диапазона RGB'))
            else:
                for packet in (items if individual or route=='single' else [b''.join(items)]):
                    ack=self.cmd(self.perkey,1,packet+b'\xff')
                    ids=packet[::4]
                    if ack[:len(ids)]!=ids:raise IOError(tr('Мышь не подтвердила адреса зон RGB'))
        # Each retry completely overwrites the staging buffer before commit.
        routes=('echo','ranges','legacy') if method=='auto' else (method,)
        for route in routes:
            try:stage(route)
            except OSError:
                if route==routes[-1]:raise
                continue
            self.cmd(self.perkey,7,bytes(5))
            time.sleep(.065)
            stage(route)
            self.cmd(self.perkey,7,bytes(5))
            return route
    def light(self,L,mask=None):
        self.capabilities()
        check_led(L,{'modes':[*self.modes,-1]})
        if L.get('smart'):L=effective(L,self.sensor())
        route=None
        m=L['mode']
        level=L['brightness']
        if m==-1:
            self.cmd(self.rgb,5,b'\x01\0\0')
            if self.cmd(self.rgb,5)[1]: raise IOError(tr('Не удалось вернуть управление мыши'))
            return
        if level==0: m=0
        if m not in self.modes: raise ValueError(tr('Эффект недоступен'))
        colors=static_colors(L,mask)
        t=word(L['period'])
        br=bytes([level])
        params={0:b'',1:colors[0]+bytes([2]),3:bytes(5)+t+br,10:static_colors(dict(L,brightness=100))[0]+t+b'\0'+br,
                4:bytes(6)+bytes((t[1],6 if L['reverse'] else 1,level,t[0])),14:bytes(6)+t[::-1]+br}[m]
        split=m==1 and not L['sync']
        if split and self.zones!=3:raise IOError(tr('Раздельное управление зонами недоступно'))
        old=self.cmd(self.rgb,5)
        self.cmd(self.rgb,5,bytes([1,3,7 if split else 5]))
        try:
            if split:
                # A global fixed effect can override the addressable LEDs.
                # Never set a global colour before sending the direct frame.
                if old[1:3]!=bytes([3,7]):time.sleep(.035)
                route=self.zone_frame(colors[::-1] if L.get('mirror') else colors,
                                      L.get('individual',False),L.get('transport','legacy'))
            else:
                self.cmd(self.rgb,1,bytes([0,self.modes[m]])+params.ljust(10,bytes(1))+bytes([1]))
            if self.cmd(self.rgb,5)[1:3]!=bytes([3,7 if split else 5]): raise IOError(tr('Мышь не передала управление RGB'))
        except Exception:
            if not old[1]: self.cmd(self.rgb,5,bytes([1,0,0]))
            raise
        return route
    def set_sensor(self,value):
        if not 50<=value<=8000 or value%50: raise ValueError(tr('DPI от 50 до 8000, шаг 50'))
        self.cmd(self.feature(0x2201),3,b'\0'+word(value))
        if self.sensor()!=value: raise IOError(tr('Мышь не подтвердила DPI'))
    def profiles(self):
        idx=self.feature(0x8100)
        if not idx or self.cmd(idx,0)[:9]!=bytes.fromhex('0104010101061000ff'):
            raise IOError(tr('Неизвестный формат памяти G102'))
        if self.cmd(idx,2)[0]!=1:raise IOError(tr('Включите встроенный профиль G102'))
        return idx
    def sector(self,idx,slot):
        # The last 16-byte read must end exactly on the 255-byte boundary.
        buf=bytearray(255)
        for pos in (*range(0,225,16),239):
            part=self.cmd(idx,5,word(slot)+word(pos))
            if len(part)!=16:raise IOError(tr('Неполный ответ при чтении профиля'))
            buf[pos:pos+16]=part
        return bytes(buf)
    def write_sector(self,idx,slot,buf):
        if slot not in (0,1) or len(buf)!=255 or buf!=ERASED and checksum(buf)!=buf:
            raise ValueError(tr('Неверные данные профиля'))
        self.cmd(idx,6,word(slot)+word(0)+word(255))
        for pos in range(0,255,16):
            self.cmd(idx,7,buf[pos:pos+16].ljust(16,b'\xff'))
        try:self.cmd(idx,8)
        except OSError:
            # C092 reports an invalid CRC for an erased sector. Verify every byte.
            if buf!=ERASED or self.sector(idx,slot)!=ERASED:raise
        if self.sector(idx,slot)!=buf:raise IOError(tr('Проверка записи памяти не прошла'))
    def live_profile(self,idx):
        slot=num(self.cmd(idx,4)[:2])
        if slot not in (1,257):raise IOError(tr('Профиль не распознан'))
        buf=self.sector(idx,slot)
        if slot==1 and checksum(buf)!=buf:raise IOError(tr('Неверная контрольная сумма профиля'))
        if buf[0] not in (1,2,4,8) or not any(buf[3:13]):raise IOError(tr('Ошибка чтения профиля'))
        return slot,buf
    def restore_profile(self,idx,backup):
        slot,directory,profile,stage,dpi=backup
        # Removing the directory reactivates ROM. Selecting ROM first is rejected.
        for s,b in ([(0,directory),(1,profile)] if slot==257 else [(1,profile),(0,directory)]):
            if self.sector(idx,s)!=b:self.write_sector(idx,s,b)
        if slot!=257 or self.cmd(idx,4)[:2]!=word(slot):self.cmd(idx,3,word(slot))
        time.sleep(.10)
        if self.cmd(idx,11)[0]!=stage:self.cmd(idx,12,bytes([stage]))
        if self.sensor()!=dpi:self.set_sensor(dpi)
        if self.cmd(idx,4)[:2]!=word(slot) or self.cmd(idx,11)[0]!=stage:
            raise IOError(tr('Переподключите USB и проверьте профиль мыши'))
    def commit_profile(self,base,data,fields):
        idx=self.profiles()
        slot,src=self.live_profile(idx)
        directory=self.sector(idx,0)
        profile=src if slot==1 else self.sector(idx,1)
        if slot==257 and (directory!=ERASED or profile!=ERASED):
            raise IOError(tr('В памяти есть неактивный профиль. Запись отменена.'))
        if slot==1 and (directory!=checksum(directory) or directory[:3]!=b'\0\1\1'):
            raise IOError(tr('Неизвестный каталог профилей. Запись отменена.'))
        stage=self.cmd(idx,11)[0]
        backup=slot,directory,profile,stage,self.sensor()
        modified=bytearray(src)
        for k,v in unpack_profile(src).items():
            if v!=base[k]:raise IOError(tr('Профиль изменён извне. Обновите данные мыши.'))
        if 'buttons' in fields:
            mappings=data['buttons']
            if len(mappings)!=6 or [1,1] not in mappings:raise ValueError(tr('Оставьте хотя бы одну левую кнопку'))
            for i,b in enumerate(mappings):
                if b==base['buttons'][i]:continue
                if tuple(b) not in BINDINGS:raise ValueError(tr('Действие недоступно'))
                modified[32+4*i:36+4*i]=BINDINGS[tuple(b)]
        if 'steps' in fields:
            vals=data['steps']
            if len(vals)!=5 or not all(v in range(0,8001,50) for v in vals) or any(i>=5 or not vals[i] for i in [stage,src[1],src[2]]):
                raise ValueError(tr('Оставьте активную, стандартную и резервную ступени DPI'))
            modified[3:13]=struct.pack('<5H',*vals)
        if 'hz' in fields:
            if data['hz'] not in (125,250,500,1000):raise ValueError(tr('Неверная частота'))
            modified[0]=1000//data['hz']
        if modified==src:return
        target=checksum(modified)
        try:
            self.write_sector(idx,1,target)
            if slot==257:
                self.write_sector(idx,0,checksum(bytes.fromhex('00010100ffff0000')+ERASED[8:]))
            self.cmd(idx,3,word(1))
            time.sleep(.12)
            if self.live_profile(idx)!=(1,target) or self.hz()!=data['hz']:
                raise IOError(tr('Мышь не подтвердила новый профиль'))
            if self.cmd(idx,11)[0]!=stage:self.cmd(idx,12,bytes([stage]))
            if self.sensor()!=data['dpi']:self.set_sensor(data['dpi'])
        except Exception as failure:
            try:self.restore_profile(idx,backup)
            except Exception as undo:raise IOError(tr('{}. Не удалось восстановить профиль. {}').format(failure, undo)) from failure
            raise IOError(tr('{}. Исходный профиль восстановлен.').format(failure)) from failure

def plain(a):
    if isinstance(a,(list,tuple)):return [plain(v) for v in a]
    if isinstance(a,str):return str(a)
    return int(a)

class Bus:
    def __init__(self):
        self.bus=dbus.SystemBus(private=True)
    def props(self,path):
        return dbus.Interface(self.bus.get_object(BASE,path,introspect=False),dbus.PROPERTIES_IFACE)
    def get(self,path,kind):
        return {str(k):plain(v) for k,v in self.props(path).GetAll(BASE+'.'+kind,timeout=3).items()}
    def set(self,path,kind,k,v):
        self.props(path).Set(BASE+'.'+kind,k,v,signature='ssv',timeout=3)
    def call(self,path,kind,f):
        method=self.bus.get_object(BASE,path,introspect=False).get_dbus_method(f,BASE+'.'+kind)
        if int(method(timeout=5))!=0: raise IOError(tr('ratbagd не принял изменение ')+f)
    def devices(self):
        for path in self.get(ROOT,'Manager')['Devices']:
            d=self.get(path,'Device')
            if d.get('DeviceType') not in (0,2) or (':046d:' not in d['Model'].lower() and 'logitech' not in d['Name'].lower()): continue
            yield path,d
    def snapshot(self,path):
        d=self.get(path,'Device')
        profiles=[(p,self.get(p,'Profile')) for p in d['Profiles']]
        p,q=next((x for x in profiles if x[1]['IsActive']),profiles[0])
        r=[self.get(i,'Resolution') for i in q['Resolutions']]
        b=[self.get(i,'Button') for i in q['Buttons']]
        l=[self.get(i,'Led') for i in q['Leds']]
        return p,q,r,b,l

from functools import lru_cache

@lru_cache(maxsize=1)
def catalog():
    import configparser
    catalog={}
    for path in Path('/usr/share/libratbag').glob('*.device'):
        reader=configparser.ConfigParser(interpolation=None,strict=False)
        try:
            reader.read(path)
            row=reader['Device']
            if row.get('DeviceType','mouse')!='mouse':continue
            for match in row['DeviceMatch'].lower().split(';'):
                if ':046d:' in match:catalog[match]=row['Name']
        except (KeyError,UnicodeError,configparser.Error,OSError):pass
    return catalog

@lru_cache(maxsize=1)
def photo_index():
    import json
    records=json.loads(Path(__file__).with_name('models.json').read_text())
    names={r['name'].upper():r for r in records}
    ids={k:r for r in records for k in r['ids']}
    aliases=dict(names)
    for label,row in names.items():
        if not label.endswith('BUSINESS'):
            for code in re.findall(r'\b[MB]\d{2,3}[A-Z]*\b',label):
                if code!='M750':aliases.setdefault(code,row)
    for short,full in [('G203 LIGHTSYNC','G102 LIGHTSYNC'),('G203 PRODIGY','G102 PRODIGY'),
                       ('G502 HERO WIRELESS','G502 LIGHTSPEED'),('G502 X WIRELESS','G502 X LIGHTSPEED'),
                       ('G PRO X WIRELESS SUPERLIGHT','PRO X SUPERLIGHT'),('G303 SHROUD','G303 SHROUD EDITION'),
                       ('G305','G305 LIGHTSPEED'),('G304','G304 LIGHTSPEED'),('G309','G309 LIGHTSPEED'),
                       ('G402','G402 HYPERION FURY'),('LIFT VERTICAL','LIFT')]:
        aliases[short]=names[full]
    return ids,sorted(aliases.items(),key=lambda x:-len(x[0]))

def photo_for(device):
    if not device or device.get('other'):return None
    ids,aliases=photo_index()
    model=device['model'].lower().split(':')
    name=' '.join(re.sub('[^0-9A-Z]+',' ',device['name'].upper().replace('X+','X PLUS')).split())
    if len(model)<3 or model[1]!='046d' and not name.startswith(('LOGITECH ','LOGI ')):return None
    if 'G502 X PLUS' in name:return next(row for alias,row in aliases if alias=='G502 X PLUS')
    if model[2] in ids and model[1]=='046d' and not (model[2]=='4074' and 'G304' in name):return ids[model[2]]
    if 'M585 M590' in name or 'M185 M235 M310' in name:return None
    for alias,row in aliases:
        if (' '+alias+' ') in (' '+name+' '):return row
    return None

def input_mice(root=Path('/sys/class/input')):
    # Walk mouse handlers only. No evdev device is opened or read.
    seen=set()
    for entry in sorted(root.glob('event*')):
        node=entry/'device'
        def get(k):
            try:return (node/k).read_text().strip()
            except OSError:return ''
        vid=get('id/vendor').lower()
        name=get('name')
        bus={'0003':'usb','0005':'bluetooth'}.get(get('id/bustype'))
        if not bus or not re.fullmatch('[a-f0-9]{4}',vid) or '/virtual/' in str(node.resolve()):continue
        try:
            rel=int(get('capabilities/rel').split()[-1],16)
            keys=int(''.join(f'{int(x,16):0{struct.calcsize("P")*2}x}' for x in get('capabilities/key').split()),16)
        except (ValueError,IndexError):continue
        if rel&3!=3 or not keys&(1<<272):continue
        if re.search(r'\b(keyboard|touchpad|headset|consumer control|touchscreen|trackpoint|pen|tablet)\b',name,re.I):continue
        pid=get('id/product').lower()
        if not re.fullmatch('[a-f0-9]{4}',pid):continue
        model=f'{bus}:{vid}:{pid}'
        uid=get('uniq')
        phys=get('phys').split('/input')[0]
        anchor=str(node.resolve().parent.parent)
        sig=(model,uid or phys or anchor)
        if sig in seen:continue
        seen.add(sig)
        yield model,uid,phys,anchor,name

def merge_inputs(found,attached,inputs,catalog):
    covered=set()
    for model,uid,phys,anchor,name in inputs:
        match=None
        for i,(base,serial,port,hid) in enumerate(attached):
            if i in covered:continue
            if hid==anchor or (model==base and ((uid and uid==serial) or (phys and phys==port))):
                match=i;break
        if match is None:
            unresolved=[i for i,(base,serial,port,hid) in enumerate(attached)
                        if i not in covered and base==model and not (serial or port)]
            if unresolved:match=unresolved[0]
        if match is not None:
            covered.add(match)
            continue
        if not name or 'receiver' in name.lower() or name.lower() in ('logitech mouse','logitech usb mouse','logitech usb optical mouse'):
            name=catalog.get(model,name)
        key=model+':0'
        other=':046d:' not in key and not re.search(r'\b(?:logitech|logi)\b',name,re.I)
        found.append(dict(path=None,name=name or tr('Неизвестная мышь'),model=key,direct=None,other=other,
                          id=ident(key+(uid or phys or anchor)),detected=True))

def without_rgb(dev):
    model=dev['model'].lower()
    name=dev['name'].upper()
    if 'G502 X PLUS' in name or 'G502 X+' in name:return False
    return (any(':046d:'+pid+':' in model for pid in ('4074','4093','c094','c098','c099')) or
            bool(re.search(r'\b(G30[45]|MX (?:MASTER|ANYWHERE|ERGO|VERTICAL)|M(?:185|190|220|325|330|500S|545|570|585|590|705|720)|PRO X (?:WIRELESS )?SUPERLIGHT)\b',name)))

def discover():
    found=[]; ports=links(); error='';attached=[]
    try:
        bus=Bus()
        for path,d in bus.devices():
            raw=path.split('/')[-1]
            try: _,port,uid,_=hid_info(SYS/raw)
            except OSError: port=uid=''
            direct=ports.pop(port,None) if ':c092:' in d['Model'].lower() else None
            found.append(dict(path=path,name=d['Name'],model=d['Model'],direct=direct,
                              id=ident(d['Model']+(uid or port or raw))))
            attached.append((':'.join(d['Model'].lower().split(':')[:3]),uid,port,str((SYS/raw/'device').resolve())))
    except Exception as e: error=str(e)
    for port,info in ports.items():
        raw,uid,name,_=info
        model='usb:046d:c092:0'
        found.append(dict(path=None,name=name,model=model,direct=info,id=ident(model+(uid or port))))
        attached.append(('usb:046d:c092',uid,port,str((SYS/raw/'device').resolve())))
    detected=list(input_mice())
    merge_inputs(found,attached,detected,catalog())
    for dev in found:
        dev['photo']=photo_for(dev)
    found.sort(key=lambda d:(bool(d.get('other')),not d['direct'],not d['path']))
    return found,error

def link(dev):
    n,uid,name,expected=dev['direct']
    return Link(n,expected)

def dpi1(r):
    v=r['Resolution']
    return v[0] if isinstance(v,list) else v

def read(dev):
    cap=dict(dpis=[],rates=[],allowed=[],modes=[],zones=0,direct=False,note='',profile='',depth=1)
    data=dict(dpi=0,hz=0,steps=[],buttons=[],led=deepcopy(RGB))
    if dev.get('other'):
        cap.update(no_rgb=False,readonly=True)
        return cap,data
    if dev['path']:
        try:
            p,q,r,b,l=Bus().snapshot(dev['path'])
            cap.update(profile=p,can_off=[2 in x['Capabilities'] and not x['IsDefault'] and not x['IsActive'] for x in r],stages=r[0]['Resolutions'] if r else [],rates=q['ReportRates'],allowed=[i['ActionTypes'] for i in b],dirty=q['IsDirty'])
            data.update(hz=q['ReportRate'],buttons=[v['Mapping'] for v in b],steps=[0 if v['IsDisabled'] else dpi1(v) for v in r])
            cap['stage_options']=[v['Resolutions'] for v in r]
            cap['lossy']=[]
            if any(isinstance(v['Resolution'],list) and len(set(v['Resolution']))>1 for v in r):
                cap['lossy']+=['steps','dpi']
            if any(any(x[k]!=l[0][k] for k in ('Mode','Brightness','EffectDuration')) for x in l[:3]):
                cap['lossy'].append('led')
            if r:
                a=next((x for x in r if x['IsActive']),r[0])
                data['dpi']=dpi1(a)
                cap['dpis']=a['Resolutions']
                cap['split']=isinstance(a['Resolution'],list)
            if l:
                cap['depth']=l[0]['ColorDepth']
                cap['zones']=min(3,len(l))
                cap['modes']=[RMODES[m] for m in l[0]['Modes'] if m in RMODES and all(m in e['Modes'] for e in l)]
                c=['#%02X%02X%02X'%tuple(i['Color']) for i in l[:3]]
                data['led'].update(mode=RMODES.get(l[0]['Mode'],0),brightness=round(l[0]['Brightness']*100/255),
                    colors=(c+[c[0]]*3)[:3],sync=len(set(c))==1,period=max(1000,min(60000,l[0]['EffectDuration'] or 5000)))
        except Exception as e:
            cap['note']=str(e)
            if not dev['direct']:cap.update(profile='',dpis=[],rates=[],modes=[],zones=0);data.update(buttons=[],steps=[],dpi=0,hz=0)
    if dev['direct']:
        with link(dev) as h:
            supported=h.capabilities()
            try:
                idx=h.profiles()
                slot,src=h.live_profile(idx)
                data.update(unpack_profile(src))
                stage=h.cmd(idx,11)[0]
                cap.update(profile='HID++',allowed=[[0,1,2,3] for _ in range(6)],
                           stages=list(range(50,8001,50)),can_off=[i not in (src[1],src[2],stage) for i in range(5)])
            except IOError as e:
                cap.update(profile='',note=str(e))
                data.update(steps=[],buttons=[])
            cap.update(direct=True,dpis=list(range(50,8001,50)),rates=[125,250,500,1000],
                       modes=[m for m in EFFECTS if m in supported or m==-1],zones=h.zones)
            data.update(dpi=h.sensor(),hz=h.hz(),led=deepcopy(RGB))

    if ':046d:c092:' in dev['model'].lower() and not cap['direct']:
        cap.update(modes=[],zones=0,note=tr('Нет прямого доступа к G102. Переподключите USB после установки.'))
    if not cap['direct'] and not cap['modes']:
        cap['no_rgb']=not dev.get('other') and without_rgb(dev)
        cap['readonly']=not cap['profile']
    return cap,data

def check_led(L,cap):
    if not isinstance(L,dict) or any(type(L.get(k)) is not int for k in ('mode','brightness','period')):
        raise ValueError(tr('Неверные параметры подсветки'))
    for key in ('sync','reverse','mirror','individual'):
        if type(L.get(key,None if key in ('sync','reverse') else False)) is not bool:
            raise ValueError(tr('Проверьте режим зон'))
    if L.get('transport','legacy') not in ('auto','legacy','ranges','echo','single'):
        raise ValueError(tr('Метод отправки RGB недоступен'))
    for key in ('colors','independent'):
        values=L.get(key,[] if key=='colors' else L.get('colors'))
        if not isinstance(values,list) or len(values)!=3 or not all(isinstance(v,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',v) for v in values):
            raise ValueError(tr('Неверные цвета зон'))
    if L['mode'] not in cap['modes'] or not 0<=L['brightness']<=100 or not 1000<=L['period']<=60000: raise ValueError(tr('Проверьте параметры подсветки'))
    smart=L.get('smart',{})
    if not isinstance(smart,dict) or len(smart)>16 or smart and (L['mode']==-1 or 1 not in cap['modes']) or not all(
        isinstance(k,str) and re.fullmatch('[1-9][0-9]{1,3}',k) and int(k) in range(50,8001,50)
        and isinstance(c,str) and re.fullmatch('#[0-9a-fA-F]{6}',c) for k,c in smart.items()):
        raise ValueError(tr('Проверьте цвета Smart RGB'))
    gains=L.get('zone_levels',[100]*3)
    if not isinstance(gains,list) or len(gains)!=3 or not all(type(v) is int and 0<=v<=100 for v in gains):
        raise ValueError(tr('Проверьте яркость зон'))
    balance=L.get('balance',[100]*3)
    if not isinstance(balance,list) or len(balance)!=3 or not all(type(v) is int and 0<=v<=150 for v in balance):
        raise ValueError(tr('Проверьте баланс RGB'))
    for key,lo,hi in [('gamma',100,250),('white_trim',0,100),('focus',0,2),('attenuation',0,100)]:
        if key in L and (type(L[key]) is not int or not lo<=L[key]<=hi):raise ValueError(tr('Проверьте калибровку'))

def save_driver(dev,cap,base,data,fields):
    bus=Bus()
    path=dev['path']
    if not path or bus.get(path,'Device')['Model']!=dev['model']: raise IOError(tr('Мышь отключена'))
    p,q,r,b,l=bus.snapshot(path)
    if p!=cap['profile'] or q['IsDirty']: raise IOError(tr('В ratbagd есть другие изменения. Закройте Piper и обновите список.'))
    U=dbus.UInt32
    writes=[]; activ=None
    def add(obj,kind,k,v): writes.append((obj,kind,k,v))
    if 'buttons' in fields:
        if len(b)!=len(data['buttons']) or not any(m==[1,1] for m in data['buttons']): raise ValueError(tr('Оставьте хотя бы одну левую кнопку'))
        for i,(before,after) in enumerate(zip(base['buttons'],data['buttons'])):
            if after==before: continue
            t,v=after
            if b[i]['Mapping']!=before: raise IOError(tr('Назначения уже изменены. Обновите список.'))
            if t not in b[i]['ActionTypes'] or (t,v) not in KEYS: raise ValueError(tr('Действие недоступно'))
            add(q['Buttons'][i],'Button','Mapping',dbus.Struct([U(t),U(v,variant_level=1)],signature='uv'))
    if 'steps' in fields or 'dpi' in fields:
        vals=list(data['steps'])
        if len(vals)!=len(r) or not any(vals):raise ValueError(tr('Проверьте ступени DPI'))
        if 'dpi' in fields:
            active=next((i for i,x in enumerate(r) if x['IsActive']),0)
            if data['dpi'] in vals:activ=q['Resolutions'][vals.index(data['dpi'])]
            else:vals[active]=data['dpi']
        if [0 if x['IsDisabled'] else dpi1(x) for x in r]!=base['steps']:
            raise IOError(tr('Ступени DPI уже изменены. Обновите список.'))
        for i,v in enumerate(vals):
            if v==base['steps'][i]:continue
            rr=q['Resolutions'][i]
            if not v and cap['can_off'][i]:
                add(rr,'Resolution','IsDisabled',dbus.Boolean(True))
                continue
            if not v or v not in r[i]['Resolutions']:raise ValueError(tr('Эта ступень недоступна'))
            if r[i]['IsDisabled']:add(rr,'Resolution','IsDisabled',dbus.Boolean(False))
            xy=isinstance(r[i]['Resolution'],list)
            val=dbus.Struct((U(v),U(v)),signature='uu',variant_level=2) if xy else U(v,variant_level=2)
            add(rr,'Resolution','Resolution',val)
    if 'hz' in fields:
        if q['ReportRate']!=base['hz']:raise IOError(tr('Частота уже изменилась. Обновите список.'))
        if data['hz'] not in q['ReportRates']:raise ValueError(tr('Неверная частота'))
        add(p,'Profile','ReportRate',U(data['hz']))
    if 'led' in fields:
        L=data['led']; m={v:k for k,v in RMODES.items()}[L['mode']]
        for i,obj in enumerate(q['Leds'][:3]):
            add(obj,'Led','Mode',U(m))
            if m in (1,3) and cap['depth']:
                c=bytes.fromhex(L['colors'][i if m==1 and not L['sync'] else 0][1:])
                add(obj,'Led','Color',dbus.Struct(tuple(map(U,c)),signature='uuu'))
            if m: add(obj,'Led','Brightness',U(round(L['brightness']*2.55)))
            if m in (2,3):add(obj,'Led','EffectDuration',U(L['period']))
    if q['Disabled'] and 102 in q['Capabilities'] and (writes or activ): writes.insert(0,(p,'Profile','Disabled',dbus.Boolean(False)))
    undo=[]
    try:
        for obj,kind,key,val in writes:
            prev=bus.props(obj).Get(BASE+'.'+kind,key,timeout=2)
            bus.set(obj,kind,key,val)
            undo.append((obj,kind,key,prev))
        if activ:bus.call(activ,'Resolution','SetActive')
        if not writes and not activ:return
        bus.call(path,'Device','Commit')
    except Exception:
        for op in reversed(undo):
            try:bus.set(*op)
            except Exception:pass
        raise
    for _ in range(20):
        time.sleep(.15)
        if not bus.get(p,'Profile')['IsDirty']:break
    else: raise IOError(tr('ratbagd не подтвердил запись'))
    for obj,kind,key,v in writes:
        if plain(bus.props(obj).Get(BASE+'.'+kind,key,timeout=2))!=plain(v):
            raise IOError(tr('ratbagd не подтвердил параметр ')+key+tr('. Обновите данные.'))

def apply(dev,cap,base,data,fields):
    if dev.get('other'):raise IOError(tr('Эта мышь не поддерживается'))
    if 'led' in fields:check_led(data['led'],cap)
    if cap['direct'] and 'dpi' in fields and data['dpi'] not in cap['dpis']:raise ValueError(tr('Недоступное значение DPI'))
    direct=cap['direct']
    driver=fields-{'led','dpi'} if direct else fields
    if not direct:
        if cap.get('readonly'):raise IOError(tr('Нет доступа к настройкам мыши'))
        if driver:save_driver(dev,cap,base,data,driver)
        return
    with link(dev) as h:
        if driver:
            if dev['path'] and Bus().snapshot(dev['path'])[1]['IsDirty']:
                raise IOError(tr('В ratbagd есть другие изменения. Закройте Piper и обновите список.'))
            h.commit_profile(base,data,driver)
        elif 'dpi' in fields:h.set_sensor(data['dpi'])
        if 'led' in fields:
            try:return h.light(data['led'])
            except Exception:
                if cap.get('saved_rgb'):
                    try:h.light(cap['saved_rgb'])
                    except Exception as undo:raise IOError(tr('Не удалось восстановить подсветку. {}').format(undo))
                raise

def effective(led,dpi):
    color=led.get('smart',{}).get(str(dpi))
    if not color:return led
    return dict(led,mode=1,sync=True,colors=[color]*3,smart={})

def firmware(dev):
    if dev.get('direct'):
        with link(dev) as h:
            idx=h.feature(3)
            if idx:
                for i in range(min(16,h.cmd(idx,0)[0])):
                    reply=h.cmd(idx,1,bytes([i]))
                    if len(reply)>=8 and not reply[0]&15 and any(reply[1:8]):
                        name=reply[1:4].decode('ascii','replace').strip()
                        return f'{name}  {reply[4]:02X}.{reply[5]:02X}  ·  B{num(reply[6:8]):04X}'
    if dev.get('path'):
        return Bus().get(dev['path'],'Device').get('FirmwareVersion') or tr('Нет данных')
    return tr('Нет данных')

def motion_fd(dev):
    # Only open the separate C092 mouse interface. Never read a keyboard or receiver.
    node,_,_,expected=dev['direct']
    if str((SYS/node).resolve())!=expected:raise IOError(tr('Мышь переподключена'))
    device,port,_,_=hid_info(SYS/node)
    for path in SYS.glob('hidraw*'):
        if hid_info(path)[:2]!=(device,port) or not port:continue
        desc=(path/'device/report_descriptor').read_bytes()
        if not desc.startswith(bytes.fromhex('05010902a1010901a100')) or b'\x85' in desc:continue
        anchor=path.resolve()
        fd=os.open('/dev/'+path.name,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
        if path.resolve()==anchor:return fd
        os.close(fd)
    raise IOError(tr('Интерфейс движения G102 недоступен.'))

def report_rate(dev):
    fd=motion_fd(dev)
    try:
        # Count actual reports over the busiest continuous half-second.
        start=time.monotonic()
        bins=[0]*40
        while (now:=time.monotonic())<start+4:
            if select.select([fd],[],[],.08)[0]:
                packet=os.read(fd,64)
                if not packet:raise IOError(tr('Мышь отключена'))
                if len(packet)==8 and any(packet[2:6]):
                    bins[min(39,int((time.monotonic()-start)*10))]+=1
        count=max(sum(bins[i:i+5]) for i in range(36))
        if count<30:raise ValueError(tr('Мало движения. Повторите тест, двигая мышь по кругу.'))
        return count*2
    finally:os.close(fd)
