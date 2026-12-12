import unittest,tempfile,zipfile
from pathlib import Path
from engine import Engine
from test_engine import book
from maintenance46 import inventory,compare
from locale410 import tr
from textconvert48 import WARNING

class Locale411(unittest.TestCase):
    def test_engine_language(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'src';src.mkdir();dst=root/'dst';state=root/'state'
            raw=book(title='Оригинал')
            with zipfile.ZipFile(src/'a.zip','w') as z:z.writestr('1.fb2',raw)
            r=Engine(src,dst,state,workers=1,limit=100_000_000,reserve=0,ui_language='en').run()
            self.assertEqual(r['verification']['issues'],0)
            catalog=(state/'Library catalog.txt').read_text(encoding='utf-8-sig')
            self.assertIn('LIBRARY CATALOG',catalog);self.assertIn('Оригинал',catalog)
            self.assertEqual(next(dst.rglob('*.fb2')).read_bytes(),raw)
    def test_comparison_language(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);a=p/'a';b=p/'b';a.mkdir();b.mkdir();(a/'Книга.fb2').write_bytes(b'abc')
            inventory(a,p/'a.sqlite');inventory(b,p/'b.sqlite');r=compare(p/'a.sqlite',p/'b.sqlite',p/'out.txt',lang='en')
            self.assertEqual(r['only_left'],1);s=(p/'out.txt').read_text(encoding='utf-8-sig');self.assertIn('Comparison by relative paths',s);self.assertIn('Книга.fb2',s)
    def test_warning(self):
        self.assertIn('high risk',tr(WARNING,'en'));self.assertEqual(tr(WARNING,'ru'),WARNING)
if __name__=='__main__':unittest.main()
