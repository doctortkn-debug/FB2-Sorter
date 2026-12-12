import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_v41 import RAW
from reader_export416 import plan_export,execute_export
from reader41 import read_payload
class Export(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);r=Path(t.name);self.a=r/'a';self.b=r/'b';self.a.mkdir();self.b.mkdir();(self.a/'Author').mkdir();self.p=self.a/'Author'/'Book.fb2';self.p.write_bytes(RAW);(self.a/'Author'/'Other.pdf').write_bytes(b'pdf')
    def plan(self,**kw):return plan_export(self.a,self.b,['Author'],**kw)
    def test_copy_repeat(self):
        p=self.plan(compress=True);self.assertEqual(len(p.entries),2);self.assertFalse(list(self.b.iterdir()));self.assertEqual(execute_export(p)['copied'],2);self.assertEqual(read_payload(self.b/'Author'/'Book.fb2.zip'),RAW);self.assertEqual(self.p.read_bytes(),RAW);self.assertEqual(execute_export(self.plan(compress=True))['same'],2)
    def test_conflict(self):
        (self.b/'Author').mkdir();(self.b/'Author'/'Book.fb2').write_bytes(b'old');p=self.plan();self.assertEqual(execute_export(p)['conflict'],1);self.assertEqual((self.b/'Author'/'Book.fb2').read_bytes(),b'old')
    def test_change(self):
        p=self.plan();self.p.write_bytes(b'changed');self.assertRaises(ValueError,execute_export,p);self.assertFalse(list(self.b.iterdir()))
    def test_space(self):
        p=self.plan(reserve=10**30);self.assertRaises(OSError,execute_export,p);self.assertFalse(list(self.b.iterdir()))
    def test_nested(self):self.assertRaises(ValueError,plan_export,self.a,self.a,['Author'])
    def test_cancel(self):
        p=self.plan()
        with patch('reader_export416.publish',side_effect=RuntimeError('cancel')):self.assertRaises(RuntimeError,execute_export,p)
        self.assertFalse(list(self.b.rglob('*.partial')));self.assertEqual(execute_export(self.plan())['copied'],2)
    def test_case_collision(self):
        (self.b/'author').mkdir();p=self.plan();self.assertTrue(all(e.status=='conflict' for e in p.entries));self.assertEqual(execute_export(p)['copied'],0)
    def test_single_and_overlap(self):
        p=plan_export(self.a,self.b,['Author','Author/Book.fb2']);self.assertEqual(len(p.entries),2)
if __name__=='__main__':unittest.main()
