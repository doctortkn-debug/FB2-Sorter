import os,tempfile,unittest
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from unittest.mock import patch
import FB2_Sorter as ui

class Filters420(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('DISPLAY'),'requires display')
    def test_filter_dialog_both_languages(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'SETTINGS',Path(tmp)/'settings.json'),patch.object(ui,'LEGACY_BASE',Path(tmp)/'legacy'):
            root=tk.Tk()
            try:
                app=ui.App(root);app.cat={'groups':[(['sf'],2,100),(['prose'],1,50)],'codes':['sf','prose'],'name':'Fixture'}
                def descendants(w):
                    for x in w.winfo_children():
                        yield x;yield from descendants(x)
                for lang,group,exclude,apply in [('en','Science fiction and fantasy','Exclude displayed','Apply'),('ru','Фантастика и фэнтези','Исключить показанные','Применить')]:
                    app.excluded=set();app.language.set(lang);app.change_language();app.filters();root.update_idletasks()
                    win=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel));widgets=list(descendants(win));tree=next(w for w in widgets if isinstance(w,ttk.Treeview));combo=next(w for w in widgets if isinstance(w,ttk.Combobox) and group in w['values']);combo.set(group);root.update_idletasks();self.assertIn('sf',tree.get_children());self.assertNotIn('prose',tree.get_children());next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')==exclude).invoke();next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')==apply).invoke();self.assertIn('sf',app.excluded);self.assertNotIn('prose',app.excluded)
            finally:root.destroy()
