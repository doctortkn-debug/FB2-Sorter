import tempfile,unittest
from pathlib import Path
from test_v41 import RAW
from reader_export416 import plan_export,execute_export,write_plan
from reader41 import read_payload,Book
from export_formats417 import transform
class Export417(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.a=self.root/'a';self.b=self.root/'b';self.a.mkdir();self.b.mkdir();(self.a/'A'/'B').mkdir(parents=True);self.p=self.a/'A'/'B'/'Book.fb2';self.p.write_bytes(RAW.replace(b'Text here.', 'Русский текст. English.'.encode()))
 def test_tree(self):
  p=plan_export(self.a,self.b,['A','A/B','A/B/Book.fb2'],structure='relative');self.assertEqual(len(p.entries),1);self.assertEqual(p.entries[0].target,'A/B/Book.fb2');self.assertEqual(execute_export(p)['copied'],1)
 def test_root(self):
  p=plan_export(self.a,self.b,['.'],structure='flat');self.assertEqual(p.entries[0].target,'Book.fb2');self.assertEqual(execute_export(p)['copied'],1)
 def test_zip_modes(self):
  z=self.a/'Z.fb2.zip';z.write_bytes(transform(self.p,'FB2.ZIP',6));p=plan_export(self.a,self.b,['Z.fb2.zip'],mapping={'FB2.ZIP':'FB2'});self.assertEqual(execute_export(p)['copied'],1);self.assertEqual((self.b/'Z.fb2').read_bytes(),self.p.read_bytes())
  p=plan_export(self.a,self.b,['Z.fb2.zip'],mapping={'FB2.ZIP':'REPACK'},level=9);self.assertEqual(execute_export(p)['copied'],1);self.assertEqual(read_payload(self.b/'Z.fb2.zip'),self.p.read_bytes())
 def test_formats(self):
  for fmt in ('EPUB','PDF'):
   p=plan_export(self.a,self.b,['.'],mapping={'FB2':fmt});self.assertEqual(p.entries[0].status,'missing',p.entries[0].error);self.assertEqual(execute_export(p)['copied'],1);self.assertEqual(execute_export(p)['same'],1)
   out=self.b/p.entries[0].target
   for dst in ('FB2','FB2.ZIP'):
    raw=transform(out,dst,6);self.assertTrue(raw)
 def test_errors(self):
  (self.a/'bad.pdf').write_bytes(b'broken');p=plan_export(self.a,self.b,['.'],mapping={'PDF':'FB2'});self.assertEqual(execute_export(p)['error'],1);self.assertEqual(len(list(self.b.rglob('*.fb2'))),1);p=plan_export(self.a,self.b,['.'],mapping={'PDF':'FB2'},fallback=True);self.assertEqual(execute_export(p)['copied'],1);self.assertEqual((self.b/'bad.pdf').read_bytes(),b'broken');write_plan(p,self.root/'plan.txt','en');self.assertIn('EXPORT PLAN',(self.root/'plan.txt').read_text(encoding='utf-8-sig'))
 def test_flat_conflict(self):
  (self.a/'Book.fb2').write_bytes(RAW);self.assertRaises(ValueError,plan_export,self.a,self.b,['.'],structure='flat')
if __name__=='__main__':unittest.main()
