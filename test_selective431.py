import tempfile,threading,unittest,zipfile,os
from pathlib import Path
from test_engine import book
from selective431 import search,export
class Selective(unittest.TestCase):
 def test_search_and_export(self):
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);src=p/'src';src.mkdir();dst=p/'dst';dst.mkdir();raw=book(title='Тёмная башня');idx=p/'index.inpx';arc=src/'a.zip';stop=threading.Event()
        with zipfile.ZipFile(arc,'w') as z:z.writestr('1.fb2',raw);z.writestr('2.fb2',book(title='Другая'))
        with zipfile.ZipFile(idx,'w') as z:z.writestr('a.inp','\x04'.join(['Автор,Иван','sf','Тёмная башня','Цикл','2','1','1','1','','fb2','','ru'])+'\n')
        orig=arc.read_bytes();rows,more=search(idx,'автор башня',stop);self.assertEqual(len(rows),1);self.assertFalse(more)
        files,errors=export(src,dst,rows,'fb2',True,stop,reserve=0);self.assertFalse(errors);self.assertEqual(Path(files[0]).read_bytes(),raw)
        files2,errors=export(src,dst,rows,'fb2',True,stop,reserve=0);self.assertFalse(files2);self.assertTrue(errors)
        files,errors=export(src,dst,rows,'fb2.zip',False,stop,reserve=0);self.assertFalse(errors)
        with zipfile.ZipFile(files[0]) as z:self.assertEqual(z.read('book.fb2'),raw)
        self.assertEqual(arc.read_bytes(),orig)
        with self.assertRaises(ValueError):export(src,src,rows,'fb2',False,stop)
        with self.assertRaises(ValueError):export(src,dst,rows,'fb2',False,stop,managed=dst)
        stop.set()
        from engine import Stop
        with self.assertRaises(Stop):search(idx,'автор',stop)
 @unittest.skipUnless(os.environ.get('DISPLAY'),'requires display')
 def test_ui_search_and_transfer(self):
    import tkinter as tk,time
    from unittest.mock import patch
    import FB2_Sorter as ui
    with tempfile.TemporaryDirectory() as t:
        p=Path(t);src=p/'src';src.mkdir();dst=p/'dst';dst.mkdir();raw=book(title='Книга');idx=p/'index.inpx'
        with zipfile.ZipFile(src/'a.zip','w') as z:z.writestr('1.fb2',raw)
        with zipfile.ZipFile(idx,'w') as z:z.writestr('a.inp','\x04'.join(['Автор,Иван','sf','Книга','Цикл','2','1','1','1','','fb2','','ru'])+'\n')
        with patch.object(ui,'SETTINGS',p/'settings.json'),patch.object(ui,'LEGACY_BASE',p/'legacy'):
            root=tk.Tk()
            try:
                app=ui.App(root);tab=app.selective_tab;app.tabs.select(2);tab.src.set(str(src));tab.idx.set(str(idx));tab.dst.set(str(dst));tab.query.set('книга')
                def wait():
                    until=time.monotonic()+5
                    while app.running and time.monotonic()<until:root.update();time.sleep(.01)
                    self.assertFalse(app.running)
                tab.find();wait();self.assertEqual(len(tab.tree.get_children()),1);tab.tree.selection_set('0')
                with patch('selective_ui431.messagebox.askyesno',return_value=True):tab.transfer();wait()
                self.assertEqual([f.read_bytes() for f in dst.rglob('*.fb2')],[raw])
                self.assertIn('Перенесено',tab.status.get())
            finally:root.destroy()
