import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import tkinter as tk
from tkinter import ttk
from ui_timers427 import after_owned, cancel_owned

@unittest.skipUnless(os.environ.get('DISPLAY'), 'requires display')
class TimerTests(unittest.TestCase):
    def test_destroy_cancels_owned_only(self):
        root = tk.Tk()
        try:
            child = ttk.Frame(root); child.pack()
            calls = []
            token = after_owned(child, 10, lambda: calls.append('dead'))
            alive = after_owned(root, 10, lambda: calls.append('alive'))
            child.destroy()
            self.assertNotIn(token, root.tk.call('after', 'info'))
            self.assertIn(alive, root.tk.call('after', 'info'))
            root.after(40, root.quit); root.mainloop()
            self.assertEqual(calls, ['alive'])
            self.assertEqual(root._fb2_pending_after, set())
        finally: root.destroy()

    def test_cancel_and_reschedule(self):
        root = tk.Tk()
        try:
            calls = []
            token = after_owned(root, 1, lambda: calls.append('cancelled'))
            cancel_owned(root, token)
            def tick():
                calls.append(1)
                after_owned(root, 10000, tick)
            after_owned(root, 1, tick)
            root.after(30, root.quit); root.mainloop()
            self.assertEqual(calls,[1]); self.assertEqual(len(root._fb2_pending_after),1)
        finally: root.destroy()
        self.assertFalse(root._fb2_pending_after)

    def test_app_root_destroy(self):
        import FB2_Sorter as ui
        with tempfile.TemporaryDirectory() as d, patch.object(ui,'SETTINGS',Path(d)/'settings.json'),patch.object(ui,'LEGACY_BASE',Path(d)/'legacy'):
            root=tk.Tk();app=ui.App(root)
            self.assertEqual(len(root._fb2_pending_after),2)
            self.assertEqual(len(app.library_tab.frame._fb2_pending_after),1)
            root.destroy(); app.disk_monitor.close()
            self.assertFalse(root._fb2_pending_after)
            self.assertFalse(app.library_tab.frame._fb2_pending_after)
            next_root=tk.Tk()
            try:
                next_root.after(1100,next_root.quit);next_root.mainloop()
            finally:next_root.destroy()
