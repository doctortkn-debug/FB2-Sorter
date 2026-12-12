import unittest,tempfile,os
from pathlib import Path
from reportlab.pdfgen import canvas
from formats47 import PdfBook,sha
from reader41 import Book,ReaderStore
class Reader421(unittest.TestCase):
 def test_pdf_outline_search(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.pdf';c=canvas.Canvas(str(p));c.bookmarkPage('a');c.addOutlineEntry('First','a');c.drawString(40,700,'Needle one');c.showPage();c.bookmarkPage('b');c.addOutlineEntry('Second','b',level=1);c.drawString(40,700,'needle two');c.save();h=sha(p);b=PdfBook(p)
   try:
    self.assertEqual(b.contents(),[(0,'First',0),(1,'Second',1)]);self.assertEqual(len(b.search_page(0,'NEEDLE')),1);self.assertEqual(len(b.search_page(1,'NEEDLE')),1);self.assertEqual(b.search_page(1,'absent'),[])
   finally:b.close()
   self.assertEqual(sha(p),h)
 def test_appearance_gui(self):
  if not os.environ.get('DISPLAY'):self.skipTest('display')
  import tkinter as tk
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text('<FictionBook><body><section><p>Test text</p></section></body></FictionBook>');r=tk.Tk();b=Book(p);w=show(r,b,p,Path(d)/'r.db','en');r.update()
   def children(x):
    for c in x.winfo_children():yield c;yield from children(c)
   def btn(name):return next(c for c in children(w) if 'button' in c.winfo_class().lower() and c.cget('text')==name)
   btn('Appearance').invoke();r.update();self.assertTrue(any(isinstance(c,tk.Toplevel) for c in children(w)));btn('Back to library').invoke();r.destroy()
   db=ReaderStore(Path(d)/'r.db');self.assertEqual(db.position('Основной',b.id),0);db.close()
