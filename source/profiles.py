"""Portable profiles and per-device undo history. This module never writes USB."""
from i18n import tr
import json, os, re, tempfile, time
from pathlib import Path
from copy import deepcopy
import hardware as hw

LIMIT=32768
NAME_ERROR=tr('Название должно содержать от 1 до 30 символов без разделителей пути.')

def valid_name(value):
    return (type(value) is str and value.isprintable() and 0<len(value.strip())<=30
            and len(value)<=30 and '/' not in value and chr(92) not in value)

LED_KEYS=set(hw.RGB)|{'transport','individual','independent','balance','gamma','zone_levels',
    'attenuation','white_trim','focus','mirror','smart'}
FIELDS={'dpi','hz','buttons','steps','led'}

def require(test,reason=tr('Неверный формат профиля.')):
    if not test:raise ValueError(reason)

def unique(items):
    result={}
    for k,v in items:
        require(k not in result,tr('Повтор поля в файле профиля.'))
        result[k]=v
    return result

def decode(blob):
    require(len(blob)<=LIMIT,tr('Файл больше 32 КБ.'))
    try:return json.loads(blob.decode('utf-8'),object_pairs_hook=unique)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as e:
        raise ValueError(tr('Не удалось прочитать файл Micaform.')) from e

def check(data,cap,base,portable=False):
    require(not cap.get('readonly') and type(data) is dict and set(data)==FIELDS)
    for k,options in [('dpi','dpis'),('hz','rates')]:
        v=data[k]
        require(type(v) is int and (v==base[k] or v in cap[options]),tr('Недоступное значение ')+k.upper())
    steps=data['steps']
    require(type(steps) is list and len(steps)==len(base['steps']),tr('Другое число ступеней DPI.'))
    for i,v in enumerate(steps):
        opts=cap['stage_options'][i] if cap.get('stage_options') and not cap['direct'] else cap.get('stages',[])
        require(type(v) is int and (v==base['steps'][i] or
            (v>0 and v in opts) or (v==0 and cap['can_off'][i])),
            tr('Недопустимая ступень DPI №')+str(i+1))
    require(not steps or any(steps),tr('Нужна хотя бы одна активная ступень.'))
    buttons=data['buttons']
    require(type(buttons) is list and len(buttons)==len(base['buttons']),tr('Другое число кнопок.'))
    for i,v in enumerate(buttons):
        if not portable and v==base['buttons'][i]:continue
        require(type(v) is list and len(v)==2 and all(type(x) is int for x in v)
            and tuple(v) in hw.KEYS and v[0] in cap['allowed'][i],
            tr('Действие кнопки №')+str(i+1)+tr(' нельзя перенести.'))
    if portable or buttons!=base['buttons']:
        require(not buttons or [1,1] in buttons,tr('Нужна хотя бы одна левая кнопка.'))
    led=data['led']
    if cap['modes']:
        require(type(led) is dict and set(led)<=LED_KEYS)
        hw.check_led(led,cap)
        require(not (led['mode']==1 and not led['sync'] and cap['zones']<2),tr('Нет отдельных зон RGB.'))
        require(not led.get('smart') or cap['direct'],tr('Smart RGB недоступен.'))
    else:require(led==base['led'],tr('Мышь не поддерживает эту подсветку.'))

def model(dev):
    return ':'.join(dev['model'].lower().split(':')[:3])

def pack(name,dev,cap,base,data,known=True):
    check(data,cap,base,True)
    exported=deepcopy(data)
    if not known or not cap['modes']:exported['led']=None
    elif exported['led']:
        for k in ('transport','individual','independent'):exported['led'].pop(k,None)
    meta=dict(format='micaform',version=1,name=name,model=model(dev),settings=exported)
    blob=json.dumps(meta,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
    unpack(blob,dev,cap,base)
    return blob

def unpack(blob,dev,cap,base):
    item=decode(blob)
    require(type(item) is dict and set(item)=={'format','version','name','model','settings'}
        and item['format']=='micaform' and type(item['version']) is int and item['version']==1,
        tr('Нужен профиль Micaform версии 1.'))
    require(item['model']==model(dev),tr('Профиль создан для другой модели мыши.'))
    name=item['name']
    require(valid_name(name),NAME_ERROR)
    data=item['settings']
    require(type(data) is dict and set(data)==FIELDS)
    if data['led'] is None:data['led']=deepcopy(base['led'])
    else:
        require(cap['modes'] and type(data['led']) is dict and
                not set(data['led'])&{'transport','individual','independent'})
        for k in ('transport','individual'):
            if k in base['led']:data['led'][k]=base['led'][k]
    check(data,cap,base,True)
    return name.strip(),data

def unique_name(name,profiles):
    idx=1
    val=name
    while val in profiles:
        idx+=1
        suffix=f' ({idx})'
        val=name[:30-len(suffix)]+suffix
    return val

def folder(root,dev):
    return root/'backups'/hw.ident(dev['id'])

def history(root,dev):
    return sorted((p for p in folder(root,dev).glob('*.json')
                   if re.fullmatch('[0-9]{19}',p.stem) and not p.is_symlink()),reverse=True)[:10]

def snapshot(root,dev,cap,before,fields,source):
    d=folder(root,dev)
    d.mkdir(mode=0o700,parents=True,exist_ok=True)
    record=dict(schema=1,id=dev['id'],model=model(dev),direct=cap['direct'],
        slot=cap['profile'].split('/')[-1],time=time.time(),settings=before,
        fields=sorted(fields),rgb=source)
    blob=json.dumps(record,ensure_ascii=False,allow_nan=False).encode()
    require(len(blob)<=LIMIT,tr('Резервная копия слишком большая. Запись отменена.'))
    with tempfile.NamedTemporaryFile(dir=d,delete=False) as f:
        try:
            f.write(blob);f.flush();os.fsync(f.fileno())
            path=d/(str(time.time_ns())+'.json')
            os.replace(f.name,path)
            fd=os.open(d,os.O_DIRECTORY|os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:Path(f.name).unlink(missing_ok=True)
    for old in sorted((p for p in d.glob('*.json') if re.fullmatch('[0-9]{19}',p.stem)),reverse=True)[10:]:
        try:old.unlink()
        except OSError:pass
    return path

def get_snapshot(path,dev,cap):
    require(not path.is_symlink() and path.is_file(),tr('Копия недоступна.'))
    with path.open('rb') as f:r=decode(f.read(LIMIT+1))
    require(type(r) is dict and set(r)=={'schema','id','model','direct','slot','time','settings','fields','rgb'}
            and type(r['schema']) is int and type(r['direct']) is bool
            and type(r['fields']) is list and all(type(k) is str for k in r['fields'])
            and type(r['settings']) is dict,tr('Повреждённая копия.'))
    require(type(r) is dict and r.get('schema')==1 and r['id']==dev['id']
        and r['model']==model(dev) and cap['direct']==r['direct']
        and r['slot']==cap['profile'].split('/')[-1] and set(r['fields'])<=FIELDS
        and set(r['settings'])==FIELDS and r['rgb'] in ('device','saved','native','unknown'),
        tr('Копия относится к другой мыши или профилю.'))
    return r

def live(dev,expected,saved):
    cap,before=hw.read(dev)
    require(cap['direct']==expected['direct'] and cap['profile']==expected['profile']
        and not cap.get('dirty') and not cap.get('readonly'),tr('Обновите подключение и повторите.'))
    source='device'
    if cap['direct']:
        with hw.link(dev) as h:
            owner=h.cmd(h.feature(0x8071),5)[1]
        if not owner:
            before['led']=dict(hw.RGB,mode=-1)
            source='native'
        elif saved and saved.get('mode')!=-1:
            before['led']=deepcopy(saved)
            hw.check_led(before['led'],cap)
            source='saved'
        else:source='unknown'
    return cap,before,source

def transfer(root,dev,expected,base,desired,fields,saved,restore=None):
    cap,before,source=live(dev,expected,saved)
    if restore:
        r=get_snapshot(restore,dev,cap)
        fields=set(r['fields'])
        if r['rgb']=='unknown':fields.discard('led')
        desired=deepcopy(before)
        for k in fields:desired[k]=deepcopy(r['settings'][k])
        fields={k for k in fields if k=='led' or desired[k]!=before[k]}
        require(fields,tr('Параметры из этой копии уже установлены или недоступны.'))
    else:
        for k in FIELDS-{'led'}:
            require(base[k]==before[k],tr('Настройки мыши изменились. Обновите данные и повторите.'))
        if not cap['direct'] and 'led' in fields:
            require(base['led']==before['led'],tr('Подсветка изменилась. Обновите данные.'))
        desired=deepcopy(desired)
    for k in FIELDS-fields:desired[k]=deepcopy(before[k])
    # Some ratbag configurations cannot be represented losslessly in the editor.
    require(not (set(cap.get('lossy',[]))&fields),tr('Эти параметры нельзя точно сохранить. Запись отменена.'))
    if cap['direct'] and 'led' not in fields:desired['led']=deepcopy(before['led'])
    check(desired,cap,before)
    affected=set(fields)
    if not cap['direct'] and fields&{'dpi','steps'}:affected.update(['steps','dpi'])
    if cap['direct'] and 'dpi' in fields and desired['led'].get('smart'):
        fields.add('led');affected.add('led')
    if cap['direct'] and fields&{'buttons','hz','steps'}:
        affected.add('dpi')
        if source=='saved':fields.add('led');affected.add('led')
    if 'buttons' in fields:
        require([1,1] in before['buttons'],tr('Исходный профиль не содержит левого клика. Откат невозможен.'))
    # Refuse to replace an unknown binding which the driver cannot reconstruct.
    if 'buttons' in fields:
        for i,(old,new) in enumerate(zip(before['buttons'],desired['buttons'])):
            if old!=new:
                require(isinstance(old,list) and all(type(v) is int for v in old) and tuple(old) in hw.KEYS and old[0] in cap['allowed'][i],
                        tr('Особое назначение нельзя восстановить. Запись отменена.'))
    require(not ('led' in fields and source=='unknown' and restore),
            tr('Текущий RGB неизвестен. Для отката сначала сохраните цвет в приложении.'))
    snapshot(root,dev,cap,before,affected,source)
    try:
        cap['saved_rgb']=before['led'] if source in ('saved','native') else None
        route=hw.apply(dev,cap,before,desired,fields)
        updated,result=hw.read(dev)
        require(updated['profile']==cap['profile'] and updated['direct']==cap['direct'],tr('Профиль сменился.'))
        for k in fields-{'led'}:
            require(result[k]==desired[k],tr('Мышь не подтвердила параметр ')+k)
        if cap['direct']:
            result['led']=deepcopy(desired['led'] if 'led' in fields else base['led'])
        return updated,result,route,fields
    except Exception as e:
        raise IOError(str(e)+tr('\nКопия сохранена. Проверьте мышь в разделе «Профили».')) from e
