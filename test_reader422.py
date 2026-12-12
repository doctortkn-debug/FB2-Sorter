import unittest,tempfile,base64,io,os,hashlib
from pathlib import Path
from PIL import Image
from reader41 import Book,ReaderStore
from conversion41 import convert

class Reader422(unittest.TestCase):
 def test_inline_images_offsets(self):
  if not os.environ.get('DISPLAY'):self.skipTest('display required')
  import tkinter as tk
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);p=d/'a.fb2';buf=io.BytesIO();Image.new('RGB',(20,30)).save(buf,format='PNG');enc=base64.b64encode(buf.getvalue()).decode();p.write_text(f'<FictionBook xmlns:l="http://www.w3.org/1999/xlink"><body><section><p>Before 😀</p><image l:href="#pic"/><image l:href="#pic"/><p><strong>After</strong> <a l:href="#note">1</a></p></section></body><body><section id="note"><p>Footnote</p></section></body><binary id="pic">{enc}</binary></FictionBook>',encoding='utf8');h=hashlib.sha256(p.read_bytes()).hexdigest();b=Book(p);z=d/'a.fb2.zip';convert(p,z);self.assertEqual(Book(z).id,b.id)
   o=b.text.index('After');db=ReaderStore(d/'r.db');db.mark('Основной',b.id,o,'After','test');db.close()
   for path in (p,z):
    root=tk.Tk();w=show(root,Book(path),path,d/'r.db','en');root.update()
    def descendants(x):
     for c in x.winfo_children():yield c;yield from descendants(c)
    t=next(c for c in descendants(w) if isinstance(c,tk.Text));self.assertEqual(t.get('1.0','end-1c'),b.text);self.assertEqual(len(t.image_names()),2)
    for tag,value in [('strong','After'),('saved_quote','After'),('link_0','1')]:
     a,e=t.tag_ranges(tag);self.assertEqual(t.get(a,e),value)
    self.assertTrue(any('primary formats' in c.cget('text') for c in descendants(w) if isinstance(c, __import__('tkinter').ttk.Label)))
    next(c for c in descendants(w) if 'button' in c.winfo_class().lower() and c.cget('text')=='Back to library').invoke();root.destroy()
   self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),h)
