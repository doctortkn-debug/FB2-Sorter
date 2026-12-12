import tkinter as tk
from pathlib import Path
from tkinter import ttk,filedialog,messagebox
from selective431 import search,export
from locale410 import tr
class SelectiveTab:
    def __init__(self,app,frame):
        self.app=app;self.frame=frame;self.books=[];self.context=None;self.widgets=[];self.active=False
        self.src=tk.StringVar();self.idx=tk.StringVar();self.dst=tk.StringVar();self.query=tk.StringVar();self.fmt=tk.StringVar(value='fb2');self.structured=tk.BooleanVar(value=True)
        for title,var,kind in [('Источник',self.src,'dir'),('INPX (обязательно)',self.idx,'file'),('Папка экспорта',self.dst,'dir')]:
            r=ttk.Frame(frame);r.pack(fill='x',pady=3);ttk.Label(r,text=title,width=23).pack(side='left');e=ttk.Entry(r,textvariable=var);e.pack(side='left',fill='x',expand=True);b=ttk.Button(r,text='Обзор…',command=lambda v=var,k=kind:app.pick(v,k));b.pack(side='left');self.widgets.extend([e,b])
        r=ttk.Frame(frame);r.pack(fill='x');b=ttk.Button(r,text='Из вкладки обработки',command=self.copy_source);b.pack(side='left');self.widgets.append(b)
        r=ttk.Frame(frame);r.pack(fill='x',pady=5);e=ttk.Entry(r,textvariable=self.query);e.pack(side='left',fill='x',expand=True);b=ttk.Button(r,text='Поиск',command=self.find);b.pack(side='left');self.widgets.extend([e,b]);e.bind('<Return>',lambda _:self.find())
        ttk.Label(frame,text='Поиск по INPX: автор, название, серия, жанр, язык. До 1000 результатов.',wraplength=900).pack(anchor='w')
        r=ttk.Frame(frame);r.pack(fill='both',expand=True);self.tree=ttk.Treeview(r,columns=('author','title','series','lang','archive'),show='headings',selectmode='extended');self.tree.pack(side='left',fill='both',expand=True);s=ttk.Scrollbar(r,command=self.tree.yview);s.pack(side='right',fill='y');self.tree.configure(yscrollcommand=s.set)
        for c,t,w in [('author','Автор',180),('title','Название',250),('series','Серия',150),('lang','Язык',60),('archive','Архив',160)]:self.tree.heading(c,text=t);self.tree.column(c,width=w)
        r=ttk.Frame(frame);r.pack(fill='x',pady=4);c=ttk.Combobox(r,textvariable=self.fmt,values=('fb2','fb2.zip'),state='readonly',width=12);c.pack(side='left');self.combo=c;b=ttk.Checkbutton(r,text='Структурировать по авторам и сериям',variable=self.structured);b.pack(side='left');self.widgets.append(b);b=ttk.Button(r,text='Перенести выбранные книги',command=self.transfer);b.pack(side='right');self.widgets.append(b);self.stopbtn=ttk.Button(r,text='Стоп',command=app.do_halt,state='disabled');self.stopbtn.pack(side='right',padx=5)
        ttk.Label(frame,text='Независимый экспорт: исходники не изменяются, рабочая база библиотеки не обновляется. Выберите отдельную папку вне управляемой библиотеки.',wraplength=900).pack(anchor='w')
        self.status=tk.StringVar();ttk.Label(frame,textvariable=self.status,wraplength=900).pack(anchor='w')
    def T(self,s):return tr(s,self.app.locale.lang)
    def copy_source(self):self.src.set(self.app.src.get());self.idx.set(self.app.idx.get())
    def controls(self):
        disabled=self.app.running or self.app.locked or self.app.library_tab.busy
        for w in self.widgets:w.configure(state='disabled' if disabled else 'normal')
        self.combo.configure(state='disabled' if disabled else 'readonly');self.stopbtn.configure(state='normal' if self.active and self.app.running and not self.app.locked else 'disabled')
        if self.active and not self.app.running:self.active=False
    def allowed(self):return not(self.app.running or self.app.locked or self.app.library_tab.busy)
    def find(self):
        if not self.allowed():return
        src,idx,q=self.src.get().strip(),self.idx.get().strip(),self.query.get().strip()
        if not src or not idx or not q or not Path(idx).is_file():messagebox.showerror(self.T('Поиск'),self.T('Укажите источник, INPX и запрос.'));return
        self.books=[];self.context=None;self.tree.delete(*self.tree.get_children());self.status.set(self.T('Поиск…'))
        def done(result):
            self.books,more=result;self.context=(src,idx)
            for i,b in enumerate(self.books):self.tree.insert('','end',iid=str(i),values=(b.author,b.title,b.series,b.language,b.archive))
            self.status.set(str(len(self.books))+('+' if more else '')+' · '+self.T('Найдено'))
        self.active=True;self.app.aux_task(self.T('Поиск'),lambda:search(idx,q,self.app.stop),done)
    def transfer(self):
        if not self.allowed():return
        if self.context!=(self.src.get().strip(),self.idx.get().strip()):messagebox.showerror(self.T('Поиск'),self.T('Повторите поиск после изменения источника.'));return
        books=[self.books[int(i)] for i in self.tree.selection()];dst=self.dst.get().strip()
        if not books or not dst:return
        if not messagebox.askyesno(self.T('Перенести выбранные книги'),f'{len(books)} → {dst}\n{self.T("Без перезаписи существующих файлов.")}'):return
        src,fmt,structured,managed=self.src.get().strip(),self.fmt.get(),self.structured.get(),self.app.dst.get().strip()
        def done(result):
            files,errors=result;self.status.set(f'{self.T("Перенесено")}: {len(files)}; {self.T("Ошибки")}: {len(errors)}')
            for line in files+errors:self.app.logline(line)
            if errors:messagebox.showwarning(self.T('Ошибки'),'\n'.join(errors[:10]))
        self.active=True;self.app.aux_task(self.T('Перенести выбранные книги'),lambda:export(src,dst,books,fmt,structured,self.app.stop,managed=managed),done)
