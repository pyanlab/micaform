"""User-session LIGHTSYNC hotplug helper. No Qt imports or desktop windows."""
import json,os,sys,time
from pathlib import Path
import pyudev
import hardware as hw

FILE=Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'nexus-mouse/config.json'

def load():
    try:
        cfg=json.loads(FILE.read_text())
        if isinstance(cfg,dict):return cfg
    except (OSError,ValueError):pass
    return {}

def pending(settings):
    return {key:pref['applied_rgb'] for key,pref in settings.items()
            if isinstance(pref,dict) and isinstance(pref.get('applied_rgb'),dict)
            and pref['applied_rgb'].get('mode')!=-1}

def sync_once(done):
    targets=pending(load())
    smart=any(l.get('smart') for l in targets.values())
    if not targets:
        done.clear()
        return 5
    ok=True
    links=hw.links()
    for path in set(done)-{info[3] for info in links.values()}:done.pop(path,None)
    for port,(node,uid,name,path) in links.items():
        key=hw.ident('usb:046d:c092:0'+(uid or port))
        led=targets.get(key)
        if not led:done.pop(path,None);continue
        if not led.get('smart') and path in done:
            done[path]=(led,None)
            continue
        try:
            with hw.Link(node,path) as h:
                # A concurrent Apply publishes new state only after USB readback.
                if pending(load()).get(key)!=led:continue
                dpi=h.sensor() if led.get('smart') else None
                color=led.get('smart',{}).get(str(dpi))
                if done.get(path)==(led,color):continue
                modes=h.capabilities()
                hw.check_led(led,{'modes':modes})
                h.light(hw.effective(led,dpi))
                done[path]=(led,color)
        except Exception as exc:
            ok=False
            print('Could not restore RGB:',exc,file=sys.stderr)
    return 3 if not ok else (.65 if smart else 5)

def suspended_seconds():
    return time.clock_gettime(time.CLOCK_BOOTTIME)-time.monotonic()

def run():
    monitor=pyudev.Monitor.from_netlink(pyudev.Context())
    monitor.filter_by('hidraw')
    monitor.start()
    done={}
    time.sleep(.8)
    while True:
        slept=suspended_seconds()
        dev=monitor.poll(timeout=sync_once(done))
        if suspended_seconds()-slept>1.:done.clear()
        if dev is not None and dev.action in ('add','remove'):
            done.pop(dev.sys_path,None)
            if dev.action=='add':time.sleep(.65)

if __name__=='__main__':run()
