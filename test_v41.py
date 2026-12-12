import unittest,tempfile,zipfile,hashlib,os
from pathlib import Path
from reader41 import Book,ReaderStore
from catalog41 import write_catalog
from conversion41 import convert
RAW=b'<?xml version="1.0" encoding="UTF-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info><book-title>Test</book-title></title-info></description><body><section><title><p>Chapter</p></title><p>Text here.</p></section></body></FictionBook>'
class Test41(unittest.TestCase):
    def test_reader_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.fb2';p.write_bytes(RAW);b=Book(p);self.assertIn('Text here.',b.text);self.assertEqual(b.toc[0][1],'Chapter')
            z=Path(d)/'test.fb2.zip';convert(p,z);self.assertEqual(Book(z).id,b.id)
            out=Path(d)/'restored.fb2';convert(z,out);self.assertEqual(out.read_bytes(),RAW)
            with self.assertRaises(FileExistsError):convert(z,out)
            db=ReaderStore(Path(d)/'reader.sqlite3');db.save('a',b.id,5);db.mark('a',b.id,5,'quote','note');db.close()
            db=ReaderStore(Path(d)/'reader.sqlite3');self.assertEqual(db.position('a',b.id),5);self.assertEqual(db.marks('a',b.id)[0][-1],'note');self.assertEqual(db.position('b',b.id),0);db.close()
    def test_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'Автор').mkdir();(p/'Автор'/'a.fb2').write_bytes(RAW);(p/'b.pdf').write_bytes(b'PDF');(p/'ignore.txt').write_text('no');out=p/'catalog.txt'
            self.assertEqual(write_catalog(p,out),(2,len(RAW)+3));t=out.read_text(encoding='utf-8-sig');self.assertIn('[+] Автор',t);self.assertNotIn('ignore.txt',t)
    def test_bad_zip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.fb2.zip'
            with zipfile.ZipFile(p,'w') as z:z.writestr('a.fb2',RAW);z.writestr('b.fb2',RAW)
            with self.assertRaises(ValueError):Book(p)
if __name__=='__main__':unittest.main()
