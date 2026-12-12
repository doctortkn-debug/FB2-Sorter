import unittest,tempfile
from pathlib import Path
from locale410 import tr
from catalog41 import write_catalog
class LocaleTests(unittest.TestCase):
    def test_translation(self):
        self.assertEqual(tr('Обработка','en'),'Processing');self.assertEqual(tr('Обработка','ru'),'Обработка');self.assertEqual(tr('Автор','en'),'Автор')
    def test_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);r=p/'books';r.mkdir();(r/'Книга.fb2').write_bytes(b'123');out=p/'out.txt'
            self.assertEqual(write_catalog(r,out,lang='en'),(1,3));t=out.read_text(encoding='utf-8-sig');self.assertIn('Книга.fb2 | 3 bytes',t);self.assertIn('Books: 1',t)
