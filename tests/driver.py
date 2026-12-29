"""Simulate G102 memory on the host. No physical device access."""
import os,sys,struct,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy
sys.path.insert(0,sys.argv.pop(1) if len(sys.argv)>1 and not sys.argv[1].startswith('-') else str(Path(__file__).resolve().parents[1]/'source'))
import hardware as hw,profiles as pf

class Memory(hw.Link):
    def __init__(self):
        raw=bytearray(hw.ERASED)
        raw[:13]=struct.pack('<BBB5H',1,1,1,400,800,1600,3200,0)
        raw[32:56]=b''.join(hw.BINDINGS[k] for k in ([(1,i) for i in range(1,6)]+[(2,hw.SPECIAL+7)]))
        self.mem={257:bytes(raw),0:hw.ERASED,1:hw.ERASED}
        self.slot=257;self.dpi=1600;self.stage=2;self.ops=[];self.fail=None
    def profiles(self):return 15
    def sector(self,idx,slot):return self.mem[slot]
    def sensor(self):return self.dpi
    def set_sensor(self,v):self.dpi=v
    def hz(self):return 1000//self.mem[self.slot][0]
    def cmd(self,idx,fn,b=b''):
        assert idx==15
        if fn==4:return hw.word(self.slot)
        if fn==11:return bytes([self.stage])
        if fn==3:self.slot=hw.num(b)
        elif fn==12:self.stage=b[0]
        elif fn==6:
            self.target=hw.num(b[:2]);self.ops.append(self.target);self.buf=b''
        elif fn==7:self.buf+=b
        elif fn==8:
            assert self.target in (0,1) and len(self.buf)==256
            self.mem[self.target]=self.buf[:255]
            if self.target==0 and self.mem[0]==hw.ERASED:self.slot=257
            if self.fail==self.target:
                self.fail=None
                raise IOError('test write failure')
        else:raise AssertionError(fn)
        return b''

class Driver(unittest.TestCase):
    def setUp(self):
        delay=patch.object(hw.time,'sleep',lambda _:None)
        delay.start();self.addCleanup(delay.stop)
        self.h=Memory()
        self.base=dict(hw.unpack_profile(self.h.mem[257]),dpi=1600)
        self.edit=deepcopy(self.base);self.edit['buttons'][3]=[3,30]
        self.edit.update(dpi=2450,hz=500,steps=[450,800,1600,3200,0])
        self.fields={'buttons','hz','steps'}
    def test_roundtrip(self):
        self.h.commit_profile(self.base,self.edit,self.fields)
        self.assertEqual(self.h.ops,[1,0])
        self.assertEqual(self.h.sensor(),2450)
        for k in self.fields:self.assertEqual(hw.unpack_profile(self.h.mem[1])[k],self.edit[k])
        self.assertEqual(self.h.mem[1][44:48],bytes.fromhex('80020004'))
        self.assertEqual(hw.checksum(self.h.mem[1]),self.h.mem[1])
    def test_keymap(self):
        self.assertEqual(set(hw.BINDINGS),set(hw.KEYS))
        for key,payload in hw.BINDINGS.items():
            raw=bytearray(self.h.mem[257]);raw[52:56]=payload
            self.assertEqual(hw.unpack_profile(raw)['buttons'][5],list(key))
    def test_rollback(self):
        for slot in (0,1):
            h=Memory();h.fail=slot;previous=deepcopy(h.mem)
            with self.assertRaisesRegex(IOError,'Исходный профиль восстановлен|Original profile restored'):
                h.commit_profile(self.base,self.edit,self.fields)
            self.assertEqual(h.mem,previous)
            self.assertEqual((h.slot,h.stage,h.sensor()),(257,2,1600))
    def test_user_rollback(self):
        h=self.h;h.commit_profile(self.base,self.edit,self.fields)
        previous=deepcopy(h.mem);h.fail=1
        with self.assertRaisesRegex(IOError,'Исходный профиль восстановлен|Original profile restored'):
            h.commit_profile(self.edit,self.base,self.fields)
        self.assertEqual(h.mem,previous);self.assertEqual(h.sensor(),2450)
    def test_invalid(self):
        for k,val in [('steps',[800,800,0,3200,0]),('steps',[123,400,800,1600,0]),
                      ('buttons',[[0,0]]*6),('buttons',[[1,1]]+[[3,999]]*5),('hz',333)]:
            with self.assertRaises(ValueError):self.h.commit_profile(self.base,dict(self.edit,**{k:val}),self.fields)
        self.assertFalse(self.h.ops)
    def test_stale(self):
        with self.assertRaises(IOError):self.h.commit_profile(dict(self.base,hz=125),self.edit,self.fields)
        self.h.mem[1]=bytes(255)
        with self.assertRaises(IOError):self.h.commit_profile(self.base,self.edit,self.fields)
        self.assertFalse(self.h.ops)
    def test_unchanged(self):
        self.h.commit_profile(self.base,self.base,self.fields)
        self.assertFalse(self.h.ops)
    def test_bad_backup(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'f'
            for data in [b'{}',b'{"schema":1}',b'[]',b'{'*40000]:
                path.write_bytes(data)
                with self.assertRaises(ValueError):pf.get_snapshot(path,{}, {})
    def test_no_device(self):
        c,data=hw.read(dict(other=True,path=None,direct=None))
        self.assertTrue(c['readonly']);self.assertFalse(data['buttons'])
        with self.assertRaises(IOError):hw.apply(dict(other=True),c,data,data,{'buttons'})
    def test_names(self):
        for invalid in [None,' ','a/b','a\\b','abc\n','a'*31,'\u202ea']:
            self.assertFalse(pf.valid_name(invalid))
        self.assertTrue(pf.valid_name('Дом и работа'))
        self.assertEqual(len(pf.unique_name('a'*30,{'a'*30})),30)
if __name__=='__main__':unittest.main()
