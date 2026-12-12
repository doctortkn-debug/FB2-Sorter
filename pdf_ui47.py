from ui_timers427 import after_owned, cancel_owned
from locale410 import tr
import tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from PIL import ImageTk
from reader41 import ReaderStore
from reader_extra415 import marks_dialog,shelf_dialog


def show_pdf(parent,book,store_path,lang="ru",initial_profile="Основной"):
    db=ReaderStore(store_path);profile=initial_profile;page=min(book.count-1,max(0,db.position(profile,book.id)));scale=1.0;db.register(book.id,book.path)
    hidden=[(c,c.pack_info()) for c in parent.pack_slaves()]
    for c,_ in hidden:c.pack_forget()
    w=ttk.Frame(parent);w.pack(fill='both',expand=True);bar=ttk.Frame(w);bar.pack(fill='x');info=tk.StringVar()
    area=ttk.Frame(w);area.pack(fill='both',expand=True);area.rowconfigure(0,weight=1);area.columnconfigure(0,weight=1)
    canvas=tk.Canvas(area,bg='#777777');canvas.grid(row=0,column=0,sticky='nsew');sy=ttk.Scrollbar(area,command=canvas.yview);sy.grid(row=0,column=1,sticky='ns');sx=ttk.Scrollbar(area,orient='horizontal',command=canvas.xview);sx.grid(row=1,column=0,sticky='ew');canvas.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
    def go(i):
        nonlocal page
        i=max(0,min(book.count-1,i))
        try:image=ImageTk.PhotoImage(book.render(i,scale))
        except Exception as e:messagebox.showerror('PDF',str(e),parent=w);return
        page=i;canvas.delete('all');canvas.create_image(0,0,image=image,anchor='nw');canvas.image=image;canvas.configure(scrollregion=(0,0,image.width(),image.height()));canvas.yview_moveto(0);canvas.xview_moveto(0);info.set(f'{"Page" if lang=="en" else "Страница"} {page+1}/{book.count} · {"zoom up to" if lang=="en" else "масштаб до"} {scale:.1f}×');db.save(profile,book.id,page)
    def zoom(d):
        nonlocal scale
        scale=max(.5,min(4,scale+d));go(page)
    def jump():
        n=simpledialog.askinteger('PDF',tr('Номер страницы',lang),initialvalue=page+1,minvalue=1,maxvalue=book.count,parent=w)
        if n:go(n-1)
    def mark():
        n=simpledialog.askstring(tr('Закладка',lang),tr('Название / заметка:',lang),parent=w)
        if n is not None:db.mark(profile,book.id,page,'',n)
    def marks():marks_dialog(w,db,profile,book.id,go,lambda:None,lang,True)
    def text():
        try:s=book.text(page)
        except Exception as e:messagebox.showerror('PDF',str(e),parent=w);return
        d=tk.Toplevel(w);d.title(tr('Текст страницы PDF',lang));t=tk.Text(d,wrap='word');t.pack(fill='both',expand=True);t.insert('1.0',s or tr('Нет текстового слоя. OCR не выполняется.',lang));t.configure(state='disabled')
    search_windows=[]
    def contents():
        try:items=book.contents()
        except Exception as e:messagebox.showerror('PDF',str(e),parent=w);return
        if not items:messagebox.showinfo('PDF','No internal outline' if lang=='en' else 'Нет встроенного оглавления',parent=w);return
        d=tk.Toplevel(w);d.title(tr('Оглавление',lang));d.geometry('600x400');l=tk.Listbox(d);l.pack(fill='both',expand=True)
        for depth,title,i in items:l.insert('end','  '*depth+title+f' [{i+1}]')
        def select(e=None):
            if l.curselection():go(items[l.curselection()[0]][2]);d.destroy()
        l.bind('<Double-1>',select);ttk.Button(d,text=tr('Перейти',lang),command=select).pack()
    def search():
        query=simpledialog.askstring(tr('Поиск',lang),tr('Текст:',lang),parent=w)
        if not query:return
        d=tk.Toplevel(w);d.title(tr('Поиск',lang));d.geometry('700x450');search_windows.append(d)
        l=tk.Listbox(d);l.pack(fill='both',expand=True);status=tk.StringVar();ttk.Label(d,textvariable=status).pack();hits=[];state={'page':0,'cancel':False}
        def tick():
            if state['cancel'] or not d.winfo_exists():return
            i=state['page']
            if i>=book.count or len(hits)>=500:
                status.set(f'{i}/{book.count} · {len(hits)}'+(' (limit 500)' if len(hits)>=500 else ''));return
            try:
                for _,snippet in book.search_page(i,query):
                    if len(hits)>=500:break
                    hits.append(i);l.insert('end',f'{i+1}: {snippet}')
            except Exception as e:status.set(str(e));return
            state['page']+=1;status.set(f'{i+1}/{book.count} · {len(hits)}');state['timer']=after_owned(d,1,tick)
        def select(e=None):
            if l.curselection():go(hits[l.curselection()[0]])
        l.bind('<Double-1>',select);ttk.Button(d,text=tr('Перейти',lang),command=select).pack();ttk.Button(d,text=tr('Отмена',lang),command=lambda:state.update(cancel=True)).pack();state['timer']=after_owned(d,1,tick)
        def cancel_timer(e):
            if e.widget==d:
                state['cancel']=True
                if state.get('timer') is not None:
                    try:cancel_owned(d,state['timer'])
                    except tk.TclError:pass
        d.bind('<Destroy>',cancel_timer,add='+')
    def close():
        for d in search_windows:
            if d.winfo_exists():d.destroy()
        db.close();book.close();w.destroy()
        for c,opts in hidden:c.pack(**opts)
    for label,fn in [('←',lambda:go(page-1)),('→',lambda:go(page+1)),(tr('Страница',lang),jump),('−',lambda:zoom(-.25)),('+',lambda:zoom(.25)),(tr('Закладка',lang),mark),(tr('Мои закладки',lang),marks),(tr('Текст страницы',lang),text),(tr('Оглавление',lang),contents),(tr('Поиск',lang),search)]:ttk.Button(bar,text=label,command=fn).pack(side='left')
    controls=ttk.Frame(w);controls.pack();profiles=tk.StringVar(value=profile);combo=ttk.Combobox(controls,textvariable=profiles,values=db.profiles(),state='readonly',width=20);combo.pack(side='left')
    def change(e=None):
        nonlocal profile
        profile=profiles.get();go(db.position(profile,book.id))
    combo.bind('<<ComboboxSelected>>',change)
    def new():
        n=simpledialog.askstring('Profile' if lang=='en' else 'Профиль','Name' if lang=='en' else 'Имя',parent=w)
        if n and n.strip():
            try:db.add_profile(n);combo.configure(values=db.profiles());profiles.set(n.strip());change()
            except ValueError as e:messagebox.showerror('Profile',str(e),parent=w)
    ttk.Button(controls,text='+',command=new).pack(side='left');ttk.Button(controls,text='My library' if lang=='en' else 'Моя библиотека',command=lambda:shelf_dialog(w,db,profile,book.id,book.path,lang)).pack(side='left')
    ttk.Button(bar,text=tr('К библиотеке',lang),command=close).pack(side='right');ttk.Label(w,textvariable=info).pack();ttk.Label(w,text='PDF: additional format; full reader functionality is not guaranteed.' if lang=='en' else 'PDF: дополнительный формат; полная поддержка функций чтения не гарантируется.').pack();go(page);return w
