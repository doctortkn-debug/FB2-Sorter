import unittest,zipfile
from test_v40 import V40,book
from engine import Blocked
class Zip43(V40):
    def z(self,**kw):return self.e(output_format='fb2.zip',**kw)
    def test_zip_exact_and_update(self):
        a,b=book(title='Один'),book(title='Два');self.archive([('1.fb2',a)]);plan=self.z().run('analyze');r=self.z().run();self.assertEqual(plan['logical'],r['plan']['logical']);self.assertEqual(r['verification']['issues'],0)
        p=next(self.dst.rglob('*.fb2.zip'));old=p.read_bytes();self.assertEqual(len(old),plan['logical']);self.assertEqual(zipfile.ZipFile(p).read('book.fb2'),a)
        self.archive([('2.fb2',b)]);r=self.z().run('update');self.assertEqual(r['verification']['issues'],0);self.assertEqual(r['plan']['historical_books'],1);self.assertEqual(p.read_bytes(),old);self.assertEqual(len(list(self.dst.rglob('*.fb2.zip'))),2)
        with self.assertRaises(Blocked):self.e().run('update')
        with self.assertRaises(Blocked):self.z(zip_level=9).run('update')
    def test_zip_levels(self):
        self.archive([('1.fb2',book())])
        for level in (1,6,9):
            r=self.z(zip_level=level,state=self.root/('state'+str(level))).run('analyze');self.assertGreater(r['logical'],0)
    def test_zip_repair_missing_and_corruption(self):
        self.archive([('1.fb2',book())]);self.z().run();p=next(self.dst.rglob('*.fb2.zip'));original=p.read_bytes();p.unlink();r=self.z().run();self.assertEqual(p.read_bytes(),original);self.assertEqual(r['verification']['issues'],0);p.write_bytes(b'corrupt');r=self.e().run('verify');self.assertEqual(r['damaged'],1)
