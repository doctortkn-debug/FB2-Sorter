import tempfile, unittest, json
from pathlib import Path
from maintenance46 import inventory
from sync49 import synchronize
class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name);self.a=self.r/'a';self.b=self.r/'b';self.a.mkdir();self.b.mkdir()
        (self.a/'new.fb2').write_bytes(b'new');(self.a/'same.pdf').write_bytes(b'same');(self.b/'same.pdf').write_bytes(b'same');(self.a/'conflict.epub').write_bytes(b'a');(self.b/'conflict.epub').write_bytes(b'b');(self.b/'extra.fb2').write_bytes(b'extra');self.db=self.r/'a.db';inventory(self.a,self.db)
    def run_sync(self,name='report',**kw):return synchronize(self.a,self.b,self.db,self.r/name,**kw)
    def test_plan_copy_repeat(self):
        self.assertEqual(self.run_sync()['missing'],1);self.assertFalse((self.b/'new.fb2').exists())
        self.assertEqual(self.run_sync('copy',execute=True)['copied'],1);self.assertEqual((self.b/'new.fb2').read_bytes(),b'new');self.assertEqual((self.b/'conflict.epub').read_bytes(),b'b');self.assertTrue((self.b/'extra.fb2').exists());self.assertEqual(self.run_sync('repeat',execute=True)['copied'],0)
    def test_stale(self):
        (self.a/'new.fb2').write_bytes(b'bad')
        with self.assertRaises(ValueError):self.run_sync(execute=True)
        self.assertFalse((self.b/'new.fb2').exists());self.assertEqual(json.loads((self.r/'report').read_text().splitlines()[-1])['status'],'interrupted')
    def test_reserve(self):
        with self.assertRaises(OSError):self.run_sync(execute=True,reserve=10**30)
        self.assertFalse((self.b/'new.fb2').exists())
    def test_nested(self):
        with self.assertRaises(ValueError):synchronize(self.a,self.a,self.db,self.r/'report')
    def test_link(self):
        (self.b/'new.fb2').symlink_to(self.a/'new.fb2');self.assertEqual(self.run_sync(execute=True)['conflict'],2);self.assertTrue((self.b/'new.fb2').is_symlink())
    def test_cancel_during_copy(self):
        from unittest.mock import patch
        def abort(*args):raise RuntimeError('cancel before publication')
        with patch('sync49.publish',side_effect=abort):
            with self.assertRaises(RuntimeError):self.run_sync(execute=True)
        self.assertFalse((self.b/'new.fb2').exists());self.assertFalse(list(self.b.glob('*.partial')))
        self.assertEqual(self.run_sync('resume',execute=True)['copied'],1)
    def test_publish_conflict(self):
        from sync49 import publish
        p=self.b/'temp';p.write_bytes(b'new');q=self.b/'same.pdf'
        with self.assertRaises(FileExistsError):publish(p,q)
        self.assertEqual(q.read_bytes(),b'same')
if __name__=='__main__':unittest.main()
