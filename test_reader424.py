import os,tempfile,unittest
from pathlib import Path
from reader41 import Book,ReaderStore
from conversion41 import convert
XML='<FictionBook><body><section><p>Before <strong>bold <emphasis>both</emphasis></strong></p><poem><stanza><v>First line</v><v>Second line</v></stanza></poem><table><tr><th>Header</th><td colspan="2">Value</td></tr><tr><td>A</td><td>B</td></tr></table><p>After</p></section></body></FictionBook>'
class Reader424(unittest.TestCase):
 def test_structure(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text(XML);b=Book(p);self.assertEqual(b.text,'Before bold both\n\nFirst line\n\nSecond line\n\nHeaderValueABAfter\n\n\n\n\n\n');self.assertEqual(b.tables[0][1][0],[('Header',True,'1','1'),('Value',False,'2','1')]);self.assertEqual([b.text[a:z] for a,z,n in b.styles if n=='v'],['First line','Second line']);q=Path(d)/'a.fb2.zip';convert(p,q);self.assertEqual(Book(q).text,b.text);self.assertEqual(Book(q).tables,b.tables)
 def test_gui(self):
  if not os.environ.get('DISPLAY'):self.skipTest('display')
  import tkinter as tk
  from tkinter import font
  from reader_ui41 import show
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.fb2';p.write_text(XML);b=Book(p);r=tk.Tk();w=show(r,b,p,Path(d)/'r.db','en');r.update()
   def children(x):
    for c in x.winfo_children():yield c;yield from children(c)
   def btn(n):return next(c for c in children(w) if 'button' in c.winfo_class().lower() and c.cget('text')==n)
   t=next(c for c in children(w) if isinstance(c,tk.Text));self.assertEqual(t.get('1.0','end-1c'),b.text);tag='combined_strong_emphasis';a,z=t.tag_ranges(tag);self.assertEqual(t.get(a,z),'both');f=font.Font(root=r,name=t.tag_cget(tag,'font'),exists=True);self.assertEqual(f.actual('weight'),'bold');self.assertEqual(f.actual('slant'),'italic');self.assertTrue(t.tag_ranges('v'));btn('Tables').invoke();r.update();self.assertTrue(any(isinstance(c,tk.Label) and c.cget('text')=='Header' for c in children(w)));btn('Back to library').invoke();r.destroy()
