import unittest,tempfile,os
from pathlib import Path
from reader41 import ReaderStore,Book
class Reader423(unittest.TestCase):
 def test_settings(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'r.db';db=ReaderStore(p);db.save('Основной','b',13);db.mark('Основной','b',13,'q','n');db.add_profile('Other');db.save_appearance('Other',{'size':22});db.close();db=ReaderStore(p)
   self.assertEqual(db.appearance('Other'),{'size':22});self.assertEqual(db.appearance('Основной'),{});self.assertEqual(db.position('Основной','b'),13);self.assertEqual(len(db.marks('Основной','b')),1);db.close()
 def test_gui_persistence(self):
  if not os.environ.get('DISPLAY'):self.skipTest('display')
  import tkinter as tk
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text('<FictionBook><body><p>Example text</p></body></FictionBook>');b=Book(p);r=tk.Tk();store=Path(d)/'r.db'
   def children(w):
    for c in w.winfo_children():yield c;yield from children(c)
   w=show(r,b,p,store,'en');r.update();next(c for c in children(w) if isinstance(c,tk.Text)).configure(padx=47,spacing2=9)
   def btn(w,name):return next(c for c in children(w) if 'button' in c.winfo_class().lower() and c.cget('text')==name)
   btn(w,'Fullscreen').invoke();r.update();btn(w,'Back to library').invoke();r.update()
   w=show(r,b,p,store,'en');r.update();t=next(c for c in children(w) if isinstance(c,tk.Text));self.assertEqual(int(t.cget('padx')),47);self.assertEqual(int(t.cget('spacing2')),9);btn(w,'Back to library').invoke();r.destroy()
