"""Reader tools: local metadata only, never modifies a book."""
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox, filedialog
from pathlib import Path

def marks_dialog(parent, db, profile, book, go, refresh, lang='ru', pdf=False):
    def L(ru,en): return en if lang=='en' else ru
    d=tk.Toplevel(parent); d.title(L('Закладки','Bookmarks')); d.geometry('680x420')
    l=tk.Listbox(d);l.pack(fill='both',expand=True);rows=[]
    def load():
        rows[:]=db.marks(profile,book);l.delete(0,'end')
        for _,o,q,n in rows:l.insert('end',f'{o+1 if pdf else o}: {n or q or "—"}')
    def selected():return rows[l.curselection()[0]] if l.curselection() else None
    def jump(e=None):
        r=selected()
        if r:go(r[1]);d.destroy()
    def edit():
        r=selected()
        if r:
            n=simpledialog.askstring(L('Заметка','Note'),L('Текст заметки','Note text'),initialvalue=r[3],parent=d)
            if n is not None:db.edit_mark(profile,book,r[0],n);load();refresh()
    def delete():
        r=selected()
        if r and messagebox.askyesno(L('Удаление','Delete'),L('Удалить закладку?','Delete bookmark?'),parent=d):db.delete(profile,book,r[0]);load();refresh()
    def export():
        p=filedialog.asksaveasfilename(parent=d,defaultextension='.txt',filetypes=[('TXT','*.txt')])
        if p:
            try:db.export_notes(profile,book,p,lang,pdf)
            except Exception as e:messagebox.showerror(L('Ошибка','Error'),str(e),parent=d)
    bar=ttk.Frame(d);bar.pack();l.bind('<Double-1>',jump)
    for label,fn in [(L('Перейти','Go'),jump),(L('Изменить','Edit'),edit),(L('Удалить','Delete'),delete),(L('Экспорт TXT','Export TXT'),export)]:ttk.Button(bar,text=label,command=fn).pack(side='left')
    load();d.transient(parent);d.grab_set();parent.wait_window(d)

def shelf_dialog(parent,db,profile,book,path,lang='ru'):
    def L(ru,en):return en if lang=='en' else ru
    db.register(book,path)
    d=tk.Toplevel(parent);d.title(L('Моя библиотека','My library'));d.geometry('500x320')
    fav=tk.BooleanVar(value=db.favorite(profile,book));ttk.Checkbutton(d,text=L('Избранное','Favorite'),variable=fav,command=lambda:db.set_favorite(profile,book,fav.get())).pack(anchor='w')
    status=tk.StringVar(value=db.read_status(profile,book));opts={'':L('Без статуса','No status'),'reading':L('Читаю','Reading'),'finished':L('Прочитано','Finished'),'planned':L('Хочу прочитать','Want to read')}
    for key,label in opts.items():ttk.Radiobutton(d,text=label,variable=status,value=key,command=lambda:db.set_status(profile,book,status.get())).pack(anchor='w')
    def add():
        n=simpledialog.askstring(L('Подборка','Collection'),L('Название','Name'),parent=d)
        if n and n.strip():db.collect(profile,book,n.strip());load()
    def remove():
        if l.curselection():db.uncollect(profile,book,l.get(l.curselection()[0]));load()
    def load():
        l.delete(0,'end')
        for n in db.collections(profile,book):l.insert('end',n)
    l=tk.Listbox(d);l.pack(fill='both',expand=True);bar=ttk.Frame(d);bar.pack();ttk.Button(bar,text=L('Добавить в подборку','Add to collection'),command=add).pack(side='left');ttk.Button(bar,text=L('Убрать','Remove'),command=remove).pack(side='left');load();d.transient(parent);d.grab_set();parent.wait_window(d)

def personal_dialog(parent,store_path,open_book,lang='ru'):
    from reader41 import ReaderStore
    def L(ru,en):return en if lang=='en' else ru
    db=ReaderStore(store_path);d=tk.Toplevel(parent);d.title(L('Моя библиотека','My library'));d.geometry('800x450')
    profile=tk.StringVar(value='Основной');mode=tk.StringVar(value='history');name=tk.StringVar();rows=[]
    bar=ttk.Frame(d);bar.pack(fill='x');combo=ttk.Combobox(bar,textvariable=profile,values=db.profiles(),state='readonly');combo.pack(side='left')
    for key,label in [('history',L('История','History')),('favorite',L('Избранное','Favorites')),('reading',L('Читаю','Reading')),('finished',L('Прочитано','Finished')),('planned',L('Хочу прочитать','Want to read')),('collection',L('Подборка','Collection'))]:ttk.Radiobutton(bar,text=label,value=key,variable=mode,command=lambda:load()).pack(side='left')
    names=ttk.Combobox(d,textvariable=name,state='readonly');names.pack(fill='x');l=tk.Listbox(d);l.pack(fill='both',expand=True)
    def load(e=None):
        p=profile.get();m=mode.get();vals=[r[0] for r in db.db.execute('SELECT DISTINCT name FROM reader_collections WHERE profile=? ORDER BY name',(p,))];names.configure(values=vals)
        if name.get() not in vals:name.set(vals[0] if vals else '')
        if m=='history':rows[:]=[(b,path) for b,path,_ in db.history(p)]
        elif m=='collection':rows[:]=db.db.execute('SELECT c.book,b.path FROM reader_collections c JOIN reader_books b ON c.book=b.book WHERE c.profile=? AND c.name=? ORDER BY b.path',(p,name.get())).fetchall()
        elif m=='favorite':rows[:]=db.db.execute('SELECT s.book,b.path FROM reader_shelf s JOIN reader_books b ON s.book=b.book WHERE s.profile=? AND s.favorite=1 ORDER BY b.path',(p,)).fetchall()
        else:rows[:]=db.db.execute('SELECT s.book,b.path FROM reader_shelf s JOIN reader_books b ON s.book=b.book WHERE s.profile=? AND s.status=? ORDER BY b.path',(p,m)).fetchall()
        l.delete(0,'end')
        for b,path in rows:l.insert('end',path or b)
    def jump(e=None):
        if l.curselection():
            b,path=rows[l.curselection()[0]]
            if not path or not Path(path).is_file():messagebox.showwarning(L('Книга','Book'),L('Файл не найден. Откройте его из нового расположения.','File not found. Open it from its new location.'),parent=d);return
            p=profile.get();d.destroy();open_book(Path(path),p,b)
    combo.bind('<<ComboboxSelected>>',load);names.bind('<<ComboboxSelected>>',load);l.bind('<Double-1>',jump);ttk.Button(d,text=L('Открыть','Open'),command=jump).pack();load();d.transient(parent);d.grab_set();parent.wait_window(d);db.close()
