from ui_timers427 import after_owned, cancel_owned
from locale410 import tr
import tkinter as tk
from tkinter import ttk,simpledialog,messagebox
from reader41 import ReaderStore, Book
from reader_extra415 import marks_dialog,shelf_dialog
from tkinter import font as tkfont

def show(parent,book,path,store_path,lang="ru",initial_profile="Основной"):
    hidden=[(child,child.pack_info()) for child in parent.pack_slaves()];w=ttk.Frame(parent);db=ReaderStore(store_path);profile=initial_profile;page=0;db.register(book.id,path)
    for child,_ in hidden:child.pack_forget()
    w.pack(fill='both',expand=True)
    toolbar=ttk.Frame(w);toolbar.pack(fill='x');info=tk.StringVar();font=tk.IntVar(value=15)
    body=ttk.Frame(w);body.pack(fill='both',expand=True);t=tk.Text(body,wrap='word',font=('Georgia',15),padx=20,pady=15);s=ttk.Scrollbar(body,command=t.yview);s.pack(side='right',fill='y');t.pack(fill='both',expand=True);t.configure(yscrollcommand=s.set)
    back=[]; fonts=[]; inline_images=[]; composite={}; family=tk.StringVar(value="Georgia")
    font_styles={'strong':{'weight':'bold'},'emphasis':{'slant':'italic'},'strikethrough':{'overstrike':True},'title':{'weight':'bold'},'subtitle':{'weight':'bold'},'cite':{'slant':'italic'},'text-author':{'slant':'italic'},'sup':{},'sub':{},'th':{'weight':'bold'},'epigraph':{'slant':'italic'}}
    def font_for(name,names):
        opts={}
        for n in names:opts.update(font_styles[n])
        size=font.get()+4 if 'title' in names else font.get()
        if 'sup' in names or 'sub' in names:size=max(8,size-3)
        f=tkfont.Font(family=family.get(),size=size);f.configure(**opts);fonts.append(f);t.tag_configure(name,font=f)
    def style_fonts():
        fonts.clear()
        for name in font_styles:font_for(name,(name,))
        for name,names in composite.items():font_for(name,names)
        t.tag_configure('sup',offset=4);t.tag_configure('sub',offset=-4)
        for name in ('poem','epigraph','cite'):t.tag_configure(name,lmargin1=24,lmargin2=24,rmargin=16)
        t.tag_configure('v',lmargin1=24,lmargin2=40,spacing1=0,spacing3=0)
        t.tag_configure('table',lmargin1=12,lmargin2=12,rmargin=12)
        t.configure(font=(family.get(),font.get()))
    def combined_styles(lo,hi):
        # Resolve overlapping font attributes without touching the text or its offsets.
        events={}
        for a,b,n in getattr(book,'styles',[]):
            if n in font_styles and a<hi and b>lo:
                events.setdefault(max(a,lo),[]).append((n,1));events.setdefault(min(b,hi),[]).append((n,-1))
        active={};prev=lo
        for pos,changes in sorted(events.items()):
            names=tuple(n for n in font_styles if active.get(n,0)>0)
            if pos>prev and len(names)>1:
                name='combined_'+'_'.join(names)
                if name not in composite:composite[name]=names;font_for(name,names)
                t.tag_add(name,text_index(prev-lo),text_index(pos-lo));t.tag_raise(name)
            for n,delta in changes:active[n]=active.get(n,0)+delta
            prev=pos
    align=tk.StringVar(value='left')
    def save_appearance():
        db.save_appearance(profile,dict(family=family.get(),size=font.get(),margin=int(t.cget('padx')),spacing=int(t.cget('spacing2')),align=align.get(),bg=t.cget('bg'),fg=t.cget('fg')))
    def load_appearance():
        a=db.appearance(profile);family.set(a.get('family','Georgia'));font.set(max(10,min(32,a.get('size',15))))
        align.set(a.get('align','left'));t.configure(padx=a.get('margin',20),spacing2=a.get('spacing',0),bg=a.get('bg','#ffffff'),fg=a.get('fg','#222222'));t.tag_configure('alignment',justify=align.get());style_fonts()
    load_appearance()
    def appearance():
        d=tk.Toplevel(w);d.title('Appearance' if lang=='en' else 'Оформление')
        ttk.Label(d,text='Font family' if lang=='en' else 'Гарнитура').pack()
        f=ttk.Combobox(d,textvariable=family,values=sorted(set(tkfont.families())),state='readonly');f.pack()
        f.bind('<<ComboboxSelected>>',lambda e:style_fonts())
        for label,option,maximum in [('Margins / Поля','padx',80),('Line spacing / Интервал','spacing2',20)]:
            ttk.Label(d,text=label).pack();ttk.Scale(d,from_=0,to=maximum,value=float(t.cget(option)),command=lambda v,k=option:t.configure(**{k:int(float(v))})).pack(fill='x')
        c=ttk.Combobox(d,textvariable=align,values=['left','center','right'],state='readonly');c.pack();c.bind('<<ComboboxSelected>>',lambda e:t.tag_configure('alignment',justify=align.get()))
    def follow(o):
        back.append(offset());go(o)
    def return_link():
        if back:go(back.pop())
    def gallery():
        from PIL import ImageTk
        lo=book.starts[page];hi=lo+len(book.chunk(page))
        items=[ident for o,ident in getattr(book,'images',[]) if lo<=o<hi or (o==hi==len(book.text))]
        if not items:messagebox.showinfo('Images' if lang=='en' else 'Иллюстрации','No images in fragment' if lang=='en' else 'В этом фрагменте нет иллюстраций',parent=w);return
        d=tk.Toplevel(w);d.title('Images' if lang=='en' else 'Иллюстрации');label=ttk.Label(d);label.pack();nav=ttk.Frame(d);nav.pack();i=[0]
        def show_image(delta=0):
            i[0]=(i[0]+delta)%len(items)
            try:
                img=ImageTk.PhotoImage(book.illustration(items[i[0]]),master=d);label.configure(image=img,text='');label.image=img
            except Exception as e:label.configure(image='',text=str(e));label.image=None
            d.title(f'{i[0]+1}/{len(items)} · {items[i[0]]}')
        ttk.Button(nav,text='←',command=lambda:show_image(-1)).pack(side='left');ttk.Button(nav,text='→',command=lambda:show_image(1)).pack(side='left');show_image()
    def tables():
        items=getattr(book,'tables',[])
        if not items:messagebox.showinfo('Tables' if lang=='en' else 'Таблицы','No tables' if lang=='en' else 'Нет таблиц',parent=w);return
        d=tk.Toplevel(w);d.title('Tables' if lang=='en' else 'Таблицы');d.geometry('750x500')
        nav=ttk.Frame(d);nav.pack(fill='x');num=tk.IntVar(value=1)
        canvas=tk.Canvas(d);vs=ttk.Scrollbar(d,orient='vertical',command=canvas.yview);hs=ttk.Scrollbar(d,orient='horizontal',command=canvas.xview)
        vs.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');canvas.pack(fill='both',expand=True);canvas.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        grid=ttk.Frame(canvas);canvas.create_window((0,0),window=grid,anchor='nw');grid.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        def render():
            for c in grid.winfo_children():c.destroy()
            try:i=max(1,min(len(items),num.get()))-1
            except tk.TclError:return
            num.set(i+1);rows=items[i][1]
            for ri,row in enumerate(rows[:100]):
                for ci,(value,header,colspan,rowspan) in enumerate(row[:30]):
                    if colspan!='1' or rowspan!='1':value+=f' [colspan={colspan}, rowspan={rowspan}]'
                    if len(value)>4000:value=value[:4000]+' …'
                    label=tk.Label(grid,text=value,justify='left',anchor='nw',wraplength=240,relief='solid',borderwidth=1,padx=5,pady=4,font=(family.get(),max(10,font.get()-2),'bold' if header else 'normal'))
                    label.grid(row=ri,column=ci,sticky='nsew')
            ttk.Label(grid,text=('Preview: up to 100 rows, 30 cells per row, 4000 characters per cell; merged cells shown as attributes.' if lang=='en' else 'Просмотр: до 100 строк, 30 ячеек на строку, 4000 символов на ячейку; объединения указаны атрибутами.')).grid(row=min(len(rows),100),column=0,columnspan=30,sticky='w')
            canvas.yview_moveto(0);canvas.xview_moveto(0)
        ttk.Spinbox(nav,from_=1,to=len(items),textvariable=num,width=6,command=render).pack(side='left')
        ttk.Button(nav,text='Show' if lang=='en' else 'Показать',command=render).pack(side='left')
        ttk.Button(nav,text='Go to text' if lang=='en' else 'К тексту',command=lambda:go(items[max(1,min(len(items),num.get()))-1][0])).pack(side='left')
        render()
    def text_index(relative):
        # Tk's default +Nc counts embedded images as positions. Explicit any
        # chars skips them and advances by Unicode characters.
        return t.index(f'1.0+{relative} any chars')
    def text_offset(index):
        return book.starts[page]+len(t.get('1.0',index))
    def offset():
        return text_offset('@0,0')
    def save():db.save(profile,book.id,offset())
    def highlights():
        t.tag_remove('saved_quote','1.0','end');t.tag_configure('saved_quote',background='#e0c46c',foreground='#222222')
        lo=book.starts[page];hi=lo+len(book.chunk(page))
        for _,o,q,n in db.marks(profile,book.id):
            if q and book.text[o:o+len(q)]==q and o<hi and o+len(q)>lo:t.tag_add('saved_quote',text_index(max(o,lo)-lo),text_index(min(o+len(q),hi)-lo))
    def go(o):
        nonlocal page
        o=max(0,min(o,len(book.text)-1));page=book.page(o);t.configure(state='normal');t.delete('1.0','end');t.insert('1.0',book.chunk(page))
        lo=book.starts[page];hi=lo+len(book.chunk(page))
        inline_images.clear()
        if isinstance(book,Book):
            from PIL import ImageTk
            items=[(a,ident) for a,ident in book.images if lo<=a<hi or a==hi==len(book.text)]
            # Limit decoded GUI images per fragment; the gallery remains available.
            for a,ident in reversed(items[:24]):
                try:
                    im=book.illustration(ident);im.thumbnail((650,480))
                    pic=ImageTk.PhotoImage(im,master=t)
                    t.image_create(text_index(a-lo),image=pic,padx=4,pady=4)
                    inline_images.append(pic)
                except Exception:
                    continue
        for tag in t.tag_names():
            if tag.startswith('link_'):t.tag_delete(tag)
        for a,b,name in getattr(book,'styles',[]):
            if a<hi and b>lo:t.tag_add(name,text_index(max(a,lo)-lo),text_index(min(b,hi)-lo))
        combined_styles(lo,hi)
        for i,(a,b,ident) in enumerate(getattr(book,'links',[])):
            if a<hi and b>lo and ident in book.anchors:
                tag=f'link_{i}';t.tag_add(tag,text_index(max(a,lo)-lo),text_index(min(b,hi)-lo));t.tag_configure(tag,underline=True,foreground='#487fb4');t.tag_bind(tag,'<Button-1>',lambda e,target=book.anchors[ident]:follow(target))
        t.tag_add('alignment','1.0','end');highlights();t.configure(state='disabled');t.yview(text_index(max(0,o-book.starts[page])));info.set(f'{"Fragment" if lang=="en" else "Фрагмент"} {page+1}/{len(book.starts)} · {100*o/len(book.text):.1f}%');db.save(profile,book.id,o)
    def step(d):go(book.starts[max(0,min(len(book.starts)-1,page+d))])
    def choose(title,items):
        d=tk.Toplevel(w);d.title(title);d.geometry('650x450');l=tk.Listbox(d);l.pack(fill='both',expand=True);sc=ttk.Scrollbar(l,command=l.yview);sc.pack(side='right',fill='y');l.configure(yscrollcommand=sc.set)
        for label,o in items:l.insert('end',label)
        def select(e=None):
            if l.curselection():go(items[l.curselection()[0]][1]);d.destroy()
        l.bind('<Double-1>',select);ttk.Button(d,text=tr('Перейти',lang),command=select).pack()
    def mark():
        q='';o=offset()
        if t.tag_ranges('sel'):
            q=t.get('sel.first','sel.last');o=text_offset('sel.first')
        n=simpledialog.askstring(tr('Закладка / заметка',lang),tr('Название или заметка:',lang),parent=w)
        if n is not None:db.mark(profile,book.id,o,q,n);highlights()
    def search():
        q=simpledialog.askstring(tr('Поиск',lang),tr('Текст:',lang),parent=w)
        if q:
            # Regex preserves original offsets even when Unicode casefold expands characters.
            import re
            hits=[]
            for m in re.finditer(re.escape(q),book.text,re.IGNORECASE):
                hits.append((book.text[max(0,m.start()-30):m.start()+80].replace('\n',' '),m.start()))
                if len(hits)>=500:break
            choose(tr('Поиск (до 500 результатов)',lang),hits)
    for label,fn in [('←',lambda:step(-1)),('→',lambda:step(1)),(tr('Оглавление',lang),lambda:choose(tr('Оглавление',lang),[('  '*d+n,o) for d,n,o in book.toc])),(tr('Закладка / заметка',lang),mark),(tr('Мои закладки',lang),lambda:marks_dialog(w,db,profile,book.id,go,highlights,lang)),(tr('Поиск',lang),search)]:ttk.Button(toolbar,text=label,command=fn).pack(side='left')
    ttk.Label(w,textvariable=info).pack();ttk.Label(w,text=('FB2 / FB2.ZIP: primary formats; inline images and gallery (limited layout).' if lang=='en' else 'FB2 / FB2.ZIP: основные форматы; иллюстрации в тексте и галерее (вёрстка ограничена).') if isinstance(book,Book) else ('EPUB: additional format; text only. Full support is not guaranteed.' if lang=='en' else 'EPUB: дополнительный формат; только текст. Полная поддержка не гарантируется.')).pack()
    controls=ttk.Frame(w);controls.pack();ttk.Label(controls,text=tr('Шрифт',lang)).pack(side='left');ttk.Spinbox(controls,from_=10,to=32,textvariable=font,width=4,command=style_fonts).pack(side='left')
    for name,bg,fg in [(tr('Светлая',lang),'#ffffff','#222222'),(tr('Сепия',lang),'#eee3ca','#302a21'),(tr('Тёмная',lang),'#242424','#eeeeee')]:ttk.Button(controls,text=name,command=lambda b=bg,f=fg:t.configure(bg=b,fg=f)).pack(side='left')
    ttk.Button(toolbar,text='Appearance' if lang=='en' else 'Оформление',command=appearance).pack(side='left')
    ttk.Button(controls,text='Images' if lang=='en' else 'Иллюстрации',command=gallery).pack(side='left')
    if isinstance(book,Book):ttk.Button(toolbar,text='Tables' if lang=='en' else 'Таблицы',command=tables).pack(side='left')
    ttk.Button(controls,text='Back link' if lang=='en' else 'Назад по ссылке',command=return_link).pack(side='left')
    profiles=tk.StringVar(value=profile);combo=ttk.Combobox(controls,textvariable=profiles,values=db.profiles(),state='readonly',width=14);combo.pack(side='left')
    def change_profile(e=None):
        nonlocal profile
        save();save_appearance();profile=profiles.get();load_appearance();back.clear();go(db.position(profile,book.id))
    combo.bind('<<ComboboxSelected>>',change_profile)
    def new_profile():
        name=simpledialog.askstring('Profile' if lang=='en' else 'Профиль','Name' if lang=='en' else 'Имя',parent=w)
        if name and name.strip():
            try:db.add_profile(name);combo.configure(values=db.profiles());profiles.set(name.strip());change_profile()
            except ValueError as e:messagebox.showerror('Profile',str(e),parent=w)
    ttk.Button(controls,text='+',command=new_profile).pack(side='left')
    ttk.Button(controls,text='My library' if lang=='en' else 'Моя библиотека',command=lambda:shelf_dialog(w,db,profile,book.id,path,lang)).pack(side='left')
    top=w.winfo_toplevel();fullscreen=[False];previous=[False]
    def toggle_fullscreen():
        if not fullscreen[0]:previous[0]=bool(top.attributes('-fullscreen'));top.attributes('-fullscreen',True);fullscreen[0]=True
        else:top.attributes('-fullscreen',previous[0]);fullscreen[0]=False
    ttk.Button(controls,text='Fullscreen' if lang=='en' else 'Полный экран',command=toggle_fullscreen).pack(side='left')
    def close():
        if fullscreen[0]:toggle_fullscreen()
        save();save_appearance();cancel_owned(w,timer[0]);db.close();w.destroy()
        for child,opts in hidden:child.pack(**opts)
    def periodic():
        if w.winfo_exists():save();save_appearance();timer[0]=after_owned(w,5000,periodic)
    ttk.Button(toolbar,text=tr('К библиотеке',lang),command=close).pack(side='right');go(db.position(profile,book.id));timer=[after_owned(w,5000,periodic)];return w
