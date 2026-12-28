import os,sys,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy
sys.path.insert(0,sys.argv.pop(1) if len(sys.argv)>1 and not sys.argv[1].startswith('-') else str(Path(__file__).resolve().parents[1]/'source'))
import hardware as hw,profiles as pf,restore

class Cases(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
    self.home=Path(t.name)
    self.dev=dict(id='private-serial-id',model='usb:046d:c092:0',direct=True)
    self.cap=dict(direct=True,dpis=[400,800,1600],rates=[500,1000],allowed=[[1,3],[1,3]],modes=[1,0,-1],zones=3,
                 stages=[400,800,1600],can_off=[False,False],profile='HID++')
    self.base=dict(buttons=[[1,1],[1,2]],dpi=800,hz=1000,steps=[400,800],led=deepcopy(hw.RGB))
    self.new=deepcopy(self.base);self.new['dpi']=1600
    self.blob=pf.pack('Тест',self.dev,self.cap,self.base,self.new)
 def un(self,blob):
    return pf.unpack(blob,self.dev,self.cap,self.base)
 def test_profile(self):
    self.assertEqual(self.un(self.blob),('Тест',self.new))
    self.assertNotIn(b'private-serial-id',self.blob)
    self.assertLess(len(self.blob),1024)
    self.assertEqual(pf.unique_name('Тест',{'Тест','Тест (2)'}),'Тест (3)')
    print('Share size',len(self.blob))
 def test_bad(self):
    for blob in [b'\xff',b'{}',b'[]',self.blob+b'X',b' '*33000,b'['*1800,b'{"a":1,"a":2}',
        self.blob.replace(b'c092',b'c098'),self.blob.replace(b'1600',b'true')]:
        with self.assertRaises(ValueError):self.un(blob)
    for k,v in [('buttons',[[1,4],[1,4]]),('buttons',[[1,1],[3,999]]),('steps',[400,0]),
        ('dpi',4000),('hz',2000),('led',dict(hw.RGB,smart={'800':'grey'})),('led',dict(hw.RGB,colors=['#FFFFFF'])),
        ('led',dict(hw.RGB,transport='ranges')),('led',dict(hw.RGB,mode=50)),('led',dict(hw.RGB,command='test'))]:
        profile=json.loads(self.blob)
        profile['settings'][k]=v
        with self.assertRaises(ValueError):self.un(json.dumps(profile).encode())
 def test_history(self):
    for i in range(13):
        path=pf.snapshot(self.home,self.dev,self.cap,self.base,{'dpi'},'native')
    self.assertEqual(len(pf.history(self.home,self.dev)),10)
    self.assertEqual(path.stat().st_mode&0o777,0o600)
    with self.assertRaises(ValueError):pf.get_snapshot(path,dict(self.dev,id='other'),self.cap)
    self.assertEqual(pf.history(self.home,dict(self.dev,id='other')),[])
 def test_failed(self):
    for why in ('disk','changed','write'):
        current=dict(self.base,dpi=400) if why=='changed' else self.base
        with patch.object(pf,'live',return_value=(self.cap,current,'device')),patch.object(hw,'apply',side_effect=OSError('USB')) as send:
            root=self.home/why
            if why=='disk':root.touch()
            with self.assertRaises((ValueError,OSError)):pf.transfer(root,self.dev,self.cap,self.base,self.new,{'dpi'},None)
            self.assertEqual(send.called,why=='write')
            self.assertEqual(bool(pf.history(root,self.dev)) if why!='disk' else False,why=='write')
 def test_smart(self):
    state={'dpi':400};sent=[]
    class Handle:
        def __init__(self,*args):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def sensor(self):return state['dpi']
        def capabilities(self):return [1]
        def light(self,x):sent.append(x['colors'][0])
    led=dict(hw.RGB,smart={'400':'#0088DD','800':'#FFCC00'})
    cfg={hw.ident('usb:046d:c092:0p'):dict(applied_rgb=led)}
    with patch.object(restore,'load',return_value=cfg),patch.object(hw,'links',return_value={'p':('node','','','path')}),patch.object(hw,'Link',Handle):
        done={}
        for value in (400,400,800,800,1600,1600):
            state['dpi']=value
            restore.sync_once(done)
        self.assertEqual(sent,['#0088DD','#FFCC00','#000000'])
        led.pop('smart')
        self.assertEqual(restore.sync_once(done),5)
        self.assertEqual(len(sent),3)
if __name__=='__main__':unittest.main()
