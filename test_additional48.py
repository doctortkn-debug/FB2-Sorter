import unittest,tempfile,zipfile
from pathlib import Path
from PIL import Image
from test_formats47 import TestFormats
from additional48 import import_collection
from textconvert48 import convert_text
from formats47 import sha,EpubBook
from reader41 import Book
class TestAdditional(unittest.TestCase):
 def test_import(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);s=r/'src';s.mkdir();p=s/'a.epub';TestFormats().epub(p);(s/'duplicate.epub').write_bytes(p.read_bytes());Image.new('RGB',(20,20)).save(s/'a.pdf');(s/'bad.pdf').write_bytes(b'bad');h=sha(p)
   out=r/'out';x=import_collection(s,out);self.assertEqual({k:x[k] for k in ('copied','duplicates','errors')},{'copied':2,'duplicates':1,'errors':1});self.assertEqual(sha(next(out.rglob('*.epub'))),h);self.assertEqual(sha(p),h)
 def test_conversion(self):
  with tempfile.TemporaryDirectory() as d:
   r=Path(d);p=r/'a.epub';TestFormats().epub(p);h=sha(p);convert_text(p,r/'a.fb2');convert_text(r/'a.fb2',r/'b.epub');self.assertIn('Hello world.',EpubBook(r/'b.epub').text);self.assertEqual(sha(p),h)
   with self.assertRaises(FileExistsError):convert_text(p,r/'a.fb2')
 def test_scan(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.pdf';Image.new('RGB',(20,20)).save(p)
   with self.assertRaises(ValueError):convert_text(p,p.with_suffix('.fb2'))
   self.assertFalse(p.with_suffix('.fb2').exists())
