import unittest,tempfile,sqlite3,os
from pathlib import Path
from reader41 import ReaderStore,Book
class Reader415(unittest.TestCase):
 def test_migration_and_shelf(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'old.db';c=sqlite3.connect(p);c.executescript("CREATE TABLE position(profile TEXT,book TEXT,offset INTEGER,PRIMARY KEY(profile,book)); CREATE TABLE marks(id INTEGER PRIMARY KEY,profile TEXT,book TEXT,offset INTEGER,quote TEXT,note TEXT); INSERT INTO position VALUES('Основной','b',42); INSERT INTO marks VALUES(1,'Основной','b',42,'quote','note');");c.close()
   db=ReaderStore(p);self.assertEqual(db.position('Основной','b'),42);db.register('b',Path(d)/'a.fb2');db.add_profile('Alice');db.set_favorite('Alice','b',True);db.set_status('Alice','b','finished');db.collect('Alice','b','Cycle');db.save('Alice','b',3);db.close();db=ReaderStore(p)
   self.assertTrue(db.favorite('Alice','b'));self.assertFalse(db.favorite('Основной','b'));self.assertEqual(db.read_status('Alice','b'),'finished');self.assertEqual(db.collections('Alice','b'),['Cycle']);self.assertEqual(db.history('Alice')[0][0],'b');self.assertFalse(db.history('Основной'));db.uncollect('Alice','b','Cycle');self.assertFalse(db.collections('Alice','b'));db.close()
 def test_mark_edit_export(self):
  with tempfile.TemporaryDirectory() as d:
   db=ReaderStore(Path(d)/'r.db');db.mark('A','b',3,'quote','old');i=db.marks('A','b')[0][0];db.edit_mark('B','b',i,'bad');self.assertEqual(db.marks('A','b')[0][3],'old');db.edit_mark('A','b',i,'new');p=Path(d)/'notes.txt';db.export_notes('A','b',p,'en');self.assertIn('quote\nnew',p.read_text());self.assertRaises(FileExistsError,db.export_notes,'A','b',p);db.delete('B','b',i);self.assertTrue(db.marks('A','b'));db.delete('A','b',i);self.assertFalse(db.marks('A','b'));db.close()
 @unittest.skipUnless(os.environ.get('DISPLAY'),'display required')
 def test_highlight(self):
  import tkinter as tk
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text('<FictionBook><body><section><p>Hello world</p></section></body></FictionBook>');b=Book(p);store=Path(d)/'r.db';db=ReaderStore(store);db.mark('Основной',b.id,b.text.index('world'),'world','note');db.close();r=tk.Tk();w=show(r,b,p,store,'en');r.update()
   def walk(x):
    for c in x.winfo_children():yield c;yield from walk(c)
   t=next(c for c in walk(w) if isinstance(c,tk.Text));a,z=t.tag_ranges('saved_quote');self.assertEqual(t.get(a,z),'world');next(c for c in walk(w) if 'button' in c.winfo_class().lower() and c.cget('text')=='Back to library').invoke();r.destroy()
