import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from diagnostics413 import smart,books_benchmark
class Diagnostics(unittest.TestCase):
    @patch('diagnostics413.shutil.which',return_value='smartctl')
    def test_smart(self,_):
        def runner(args,**kw):
            self.assertEqual(args,['smartctl','-j','-a','/dev/pd0']);return SimpleNamespace(returncode=8,stdout=json.dumps({'smart_status':{'passed':False},'temperature':{'current':42}}))
        r=smart('/dev/pd0',runner);self.assertIs(r['passed'],False);self.assertEqual(r['temperature_c'],42);self.assertIsNone(r['ata_raw_pending'])
    @patch('diagnostics413.shutil.which',return_value='smartctl')
    def test_smart_error(self,_):
        with self.assertRaises(RuntimeError):smart('/dev/pd0',lambda *a,**k:SimpleNamespace(returncode=2,stdout='{}'))
        with self.assertRaises(ValueError):smart('/dev/pd0;evil')
    def test_books(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);b=p/'book.fb2';b.write_text('<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info><book-title>Test</book-title></title-info></description><body><section><p>Test text</p></section></body></FictionBook>');before=b.read_bytes()
            r=books_benchmark([b,b],p,batch=16,reserve=0);self.assertEqual(r['commits'],1);self.assertTrue(r['sha256_ok']);self.assertEqual(b.read_bytes(),before);self.assertEqual(list(p.iterdir()),[b])
    def test_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);b=p/'book.fb2';b.write_text('keep');n=0
            def tick():
                nonlocal n;n+=1
                if n>=2:raise RuntimeError('cancel')
            with self.assertRaises(RuntimeError):books_benchmark([b],p,reserve=0,tick=tick)
            self.assertEqual(list(p.iterdir()),[b])
