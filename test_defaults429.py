import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
import FB2_Sorter as ui

@unittest.skipUnless(os.environ.get('DISPLAY'), 'requires display')
class Defaults429(unittest.TestCase):
    def test_legacy_language_filter_not_inherited(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); legacy=p/'legacy'; legacy.mkdir()
            (legacy/'settings.json').write_text(json.dumps({'russian_only':True,'excluded':['sf']}),encoding='utf8')
            with patch.object(ui,'SETTINGS',p/'settings.json'),patch.object(ui,'LEGACY_BASE',legacy):
                root=tk.Tk()
                try:
                    app=ui.App(root)
                    self.assertFalse(app.russian_only.get());self.assertFalse(app.excluded)
                    self.assertEqual(app.mode.get(),'Только анализ')
                    self.assertEqual(app.profiles['Прежние фильтры v3.5'],{'genres':['sf'],'russian_only':True})
                    self.assertEqual(app.write_batch.get(),1);self.assertEqual(app.output_format.get(),'fb2')
                finally:root.destroy()
