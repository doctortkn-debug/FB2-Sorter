import unittest,tempfile,zipfile,shutil,sqlite3,contextlib
from pathlib import Path
from engine import Engine,volume_identity
from test_engine import book
from maintenance46 import snapshot
from restore412 import restore_snapshot

class Restore(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.r=Path(self.tmp.name);self.src=self.r/'src';self.src.mkdir();self.dst=self.r/'dst';self.state=self.r/'state'
        with zipfile.ZipFile(self.src/'a.zip','w') as z:z.writestr('1.fb2',book(title='Test'))
        Engine(self.src,self.dst,self.state,workers=1,limit=100_000_000,reserve=0).run()
        self.snap=Path(snapshot(self.dst,self.state));self.copy=self.r/'copy';shutil.copytree(self.dst,self.copy)
        self.new=self.r/'new';self.p=next(self.copy.rglob('*.fb2'))
    def test_restore(self):
        original=(self.snap/'state.sqlite3').read_bytes();raw=self.p.read_bytes()
        result=restore_snapshot(self.snap,self.copy,self.new,lang='en');self.assertEqual(result['verified_exports'],1)
        self.assertEqual((self.snap/'state.sqlite3').read_bytes(),original);self.assertEqual(self.p.read_bytes(),raw)
        with contextlib.closing(sqlite3.connect(self.new/'state.sqlite3')) as db:
            cfg=dict(db.execute('select k,v from config'));self.assertEqual(cfg['destination'],str(self.copy));self.assertEqual(cfg['destination_volume'],volume_identity(self.copy))
        self.assertEqual(Engine(self.src,self.copy,self.new,workers=1,limit=100_000_000,reserve=0).run('verify')['issues'],0)
        with self.assertRaises(ValueError):restore_snapshot(self.snap,self.copy,self.new)
    def test_modified(self):
        self.p.write_bytes(b'broken')
        with self.assertRaises(ValueError):restore_snapshot(self.snap,self.copy,self.new)
        self.assertFalse(self.new.exists())
    def test_missing(self):
        self.p.unlink()
        with self.assertRaises(FileNotFoundError):restore_snapshot(self.snap,self.copy,self.new)
        self.assertFalse(self.new.exists())
    def test_cancel(self):
        def stop():raise RuntimeError('stop')
        with self.assertRaises(RuntimeError):restore_snapshot(self.snap,self.copy,self.new,stop)
        self.assertFalse(self.new.exists())
if __name__=='__main__':unittest.main()
