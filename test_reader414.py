import unittest,tempfile,base64,io,os
from pathlib import Path
from PIL import Image
from reader41 import Book,ReaderStore
class Reader414(unittest.TestCase):
 def test_rich(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';buf=io.BytesIO();Image.new('RGB',(10,20)).save(buf,format='PNG');enc=base64.b64encode(buf.getvalue()).decode();p.write_text(f'<FictionBook xmlns:l="http://www.w3.org/1999/xlink"><body><section><p>Before <strong>bold</strong> <a l:href="#note">1</a></p><image l:href="#pic"/></section></body><body><section id="note"><p>Footnote</p></section></body><binary id="pic">{enc}</binary></FictionBook>');b=Book(p);self.assertEqual(b.text[b.styles[0][0]:b.styles[0][1]],'bold');self.assertEqual(b.text[b.anchors['note']:][:8],'Footnote');self.assertEqual(b.links[0][2],'note');self.assertEqual(b.illustration('pic').size,(10,20));self.assertEqual(b.images[0][1],'pic')
 def test_profiles(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'r.db';db=ReaderStore(p);db.save('Основной','b',42);db.add_profile('Alice');db.save('Alice','b',17);db.mark('Alice','b',17,'q','n');db.close();db=ReaderStore(p);self.assertIn('Alice',db.profiles());self.assertEqual(db.position('Основной','b'),42);self.assertEqual(db.position('Alice','b'),17);self.assertFalse(db.marks('Основной','b'));db.close()
 def test_gui(self):
  if not os.environ.get('DISPLAY'):self.skipTest('requires display')
  import tkinter as tk
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text('<FictionBook><body><section><p><strong>bold</strong> text</p></section></body></FictionBook>');r=tk.Tk();w=show(r,Book(p),p,Path(d)/'r.db','en');r.update();self.assertTrue(w.winfo_exists());
   def descendants(x):
    for c in x.winfo_children():yield c;yield from descendants(c)
   self.assertTrue(next(c for c in descendants(w) if isinstance(c,tk.Text)).tag_ranges('strong'));next(c for c in descendants(w) if 'button' in c.winfo_class().lower() and c.cget('text')=='Back to library').invoke();r.destroy()
