import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
import FB2_Sorter as ui
from locale410 import tr
RU='Разработано для архивов Флибусты и Либрусека (FB2). Совместимость с другими книжными архивами не проверена.'
EN='Designed for Flibusta and Librusec archives (FB2). Compatibility with other book archives has not been tested.'
class ScopeTests(unittest.TestCase):
    def test_translation(self):
        self.assertEqual(tr(RU,'en'),EN)
        self.assertEqual(tr(RU,'ru'),RU)
    @unittest.skipUnless(os.environ.get('DISPLAY'),'requires display')
    def test_scope_ui(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui,'SETTINGS',Path(tmp)/'settings.json'),patch.object(ui,'LEGACY_BASE',Path(tmp)/'legacy'):
            root=tk.Tk()
            try:
                app=ui.App(root); mode=app.mode.get()
                for lang,msg in [('en',EN),('ru',RU)]:
                    app.language.set(lang);app.change_language();root.update_idletasks()
                    self.assertEqual(app.archive_scope.cget('text'),msg)
                    self.assertEqual(app.mode.get(),mode)
                    self.assertEqual(len(app.tabs.tabs()),3)
                    self.assertTrue(app.archive_scope.winfo_ismapped())
            finally:root.destroy()
