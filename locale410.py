"""Display-only localization. Canonical mode names and paths remain unchanged."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk

EN=json.loads(Path(__file__).with_name('locale_en.json').read_text(encoding='utf-8'))
def tr(text,lang):
    return EN.get(text,text) if lang=='en' else text

class Locale:
    def __init__(self,app):
        self.app=app;self.lang=app.settings.get('ui_language','ru');self.lang=self.lang if self.lang in ('ru','en') else 'ru'
        self.labels=[];self.headings=[];self.variables=[]
    def collect(self,w):
        if 'text' in w.keys() and 'textvariable' in w.keys() and not w.cget('textvariable'):
            s=w.cget('text')
            if s in EN:self.labels.append((w,s))
        elif isinstance(w,ttk.Label) and w.cget("textvariable"):
            name=str(w.cget("textvariable"))
            for var in [self.app.stage,self.app.detail,self.app.status,self.app.disk_status,self.app.disk_src_line,self.app.disk_dst_line,self.app.disk_forecast_line,self.app.library_tab.status,self.app.library_tab.audit_status]:
                if str(var)==name:self.bind_display(w,var);break
        elif isinstance(w,ttk.LabelFrame):
            s=w.cget('text')
            if s in EN:self.labels.append((w,s))
        if isinstance(w,ttk.Treeview):
            for col in ('#0',*w['columns']):
                s=w.heading(col,'text')
                if s in EN:self.headings.append((w,col,s))
        for child in w.winfo_children():self.collect(child)
    def bind_display(self,widget,canonical):
        shown=tk.StringVar(master=widget)
        widget.configure(textvariable=shown)
        def update(*_):shown.set(tr(canonical.get(),self.lang))
        canonical.trace_add('write',update);self.variables.append(update);update()
    def apply(self):
        a=self.app
        for w,s in self.labels:
            if w.winfo_exists():w.configure(text=tr(s,self.lang))
        for w,col,s in self.headings:
            if w.winfo_exists():w.heading(col,text=tr(s,self.lang))
        for i,s in enumerate(('Обработка','Библиотека','Перенос отдельных книг')):a.tabs.tab(i,text=tr(s,self.lang))
        a.combo.configure(values=[tr(s,self.lang) for s in a.mode_names]);a.mode_display.set(tr(a.mode.get(),self.lang))
        for update in self.variables:update()
        a.controls()
