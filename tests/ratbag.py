"""Non-USB regression tests for ratbagd request validation and recovery."""
from pathlib import Path
import sys,unittest
from copy import deepcopy
from unittest.mock import patch
sys.path.insert(0,sys.argv.pop(1) if len(sys.argv)>1 and not sys.argv[1].startswith('-') else str(Path(__file__).resolve().parents[1]/'source'))
import hardware as h
import profiles as pf
dev=dict(name='G305',model='usb:046d:4074:0',direct=None,path='/d',id='test')
class FakeBus:
    def __init__(self):
        self.p=dict(ReportRates=[125,500,1000],ReportRate=500,IsDirty=False,Buttons=['/a','/b'],
          Resolutions=['/r1','/r2'],Leds=[],Disabled=False,Capabilities=[])
        self.r=[dict(IsDefault=i==0,IsActive=i==0,IsDisabled=False,Resolution=value,
           Resolutions=opts,Capabilities=[2]) for i,(value,opts) in enumerate([(800,[400,800,1600]),(1600,[800,1600,3200])])]
        self.b=[dict(ActionTypes=[0,1,3],Mapping=[1,i]) for i in [1,2]]
        self.objects=dict(zip(['/p','/r1','/r2','/a','/b'],[self.p,*self.r,*self.b]))
        self.fail=False;self.calls=[];self.ops=[]
    def snapshot(self,path):return deepcopy(('/p',self.p,self.r,self.b,[]))
    def get(self,obj,kind):return {'Model':dev['model']} if obj=='/d' else self.objects[obj]
    def props(self,obj):
        obj=self.objects[obj]
        class Properties:
            def Get(self,interface,key,timeout):return obj[key]
        return Properties()
    def set(self,obj,kind,key,val):
        if self.fail and key=='ReportRate':raise IOError('simulated error')
        self.ops.append((obj,key))
        self.objects[obj][key]=h.plain(val)
    def call(self,obj,kind,method):
        self.calls.append(method)
        if method=='SetActive':
            for key in self.p['Resolutions']:self.objects[key]['IsActive']=obj==key
class Backend(unittest.TestCase):
    def setUp(self):
        self.fake=FakeBus()
        for hook in [patch.object(h,'Bus',return_value=self.fake),patch.object(h.time,'sleep',lambda _:None)]:
            hook.start();self.addCleanup(hook.stop)
        self.cap,self.data=h.read(dev)
    def apply(self,**changes):
        target=dict(self.data,**changes)
        pf.check(target,self.cap,self.data)
        h.apply(dev,self.cap,self.data,target,set(changes))
        return h.read(dev)[1]
    def test_select_dpi(self):
        self.assertEqual(self.apply(dpi=1600)['dpi'],1600)
        self.assertEqual(self.fake.calls,['SetActive','Commit'])
    def test_custom_dpi(self):
        state=self.apply(dpi=400)
        self.assertEqual(state['steps'],[400,1600])
    def test_steps(self):
        self.assertEqual(self.apply(steps=[800,3200])['steps'],[800,3200])
        with self.assertRaises(ValueError):self.apply(steps=[800,400])
    def test_dirty(self):
        self.fake.p['IsDirty']=True
        with self.assertRaises(IOError):self.apply(hz=1000)
        self.assertFalse(self.fake.ops)
    def test_stale(self):
        self.fake.p['ReportRate']=125
        with self.assertRaises(IOError):self.apply(hz=1000)
        self.fake.r[0]['Resolution']=400
        with self.assertRaises(IOError):self.apply(dpi=1600)
        self.assertFalse(self.fake.ops)
    def test_undo(self):
        self.fake.fail=True
        with self.assertRaises(IOError):self.apply(buttons=[[1,1],[3,30]],hz=1000)
        self.assertEqual(self.fake.b[1]['Mapping'],[1,2])
        self.assertFalse(self.fake.calls)
    def test_buttons(self):
        self.assertEqual(self.apply(buttons=[[1,1],[3,30]])['buttons'][1],[3,30])
    def test_rate(self):self.assertEqual(self.apply(hz=1000)['hz'],1000)
    def test_no_driver(self):
        with patch.object(h,'Bus',side_effect=IOError('test')):
            c,b=h.read(dev)
            self.assertTrue(c['readonly']);self.assertFalse(b['buttons'])
if __name__=='__main__':unittest.main()
