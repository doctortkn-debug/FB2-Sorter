from ui_timers427 import after_owned, cancel_owned
from locale410 import tr
"""Filesystem browser, deliberately independent of source ZIP archives."""
import os, subprocess, tkinter as tk, contextlib, queue, threading, json
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
from library_audit import is_link, checked_path, audit_project
from migration import ro
from catalog41 import supported,write_catalog

class LibraryTab:
    def __init__(self,app,frame):
        self.app=app; self.frame=frame; self.root=None; self.folder=None; self.entries=[]; self.page=0; self.paths={}; self.jobs=queue.Queue(); self.busy=False; self.audit_busy=False; self.widgets=[]; self.generation=0
        self.path=tk.StringVar(value=''); self.query=tk.StringVar(); self.status=tk.StringVar(value='Выберите папку записанной библиотеки.'); self.audit_status=tk.StringVar(value='Проверка после переноса: ещё не запускалась в этой сессии.')
        top=ttk.Frame(frame);top.pack(fill='x',pady=5);ttk.Label(top,text='Папка библиотеки').pack(side='left');self.entry=ttk.Entry(top,textvariable=self.path);self.entry.pack(side='left',fill='x',expand=True,padx=5);self.widgets.append(self.entry)
        self.button(top,'Обзор…',self.pick);self.button(top,'Из назначения',self.use_destination);self.button(top,'Открыть',self.load_root)
        nav=ttk.Frame(frame);nav.pack(fill='x',pady=5);self.button(nav,'Вверх',self.up);self.button(nav,'Обновить',self.refresh);self.button(nav,'Моя библиотека',self.personal);self.button(nav,'Экспорт на внешний носитель / читалку',self.export_reader);self.location=tk.StringVar(value='—');ttk.Label(nav,textvariable=self.location).pack(side='left',fill='x',expand=True,padx=8)
        search=ttk.Frame(frame);search.pack(fill='x');ttk.Label(search,text='Поиск по именам').pack(side='left');e=ttk.Entry(search,textvariable=self.query);e.pack(side='left',fill='x',expand=True,padx=6);self.widgets.append(e);self.button(search,'В папке',self.filter);self.button(search,'По записанному каталогу',self.search_catalog)
        area=ttk.Frame(frame);area.pack(fill='both',expand=True,pady=5);area.columnconfigure(0,weight=1);area.rowconfigure(0,weight=1)
        self.tree=ttk.Treeview(area,columns=('kind','size'),show='tree headings',selectmode='extended');self.tree.heading('#0',text='Имя / путь');self.tree.heading('kind',text='Тип');self.tree.heading('size',text='Размер');self.tree.column('#0',width=750);self.tree.column('kind',width=95,stretch=False);self.tree.column('size',width=105,stretch=False);self.tree.grid(row=0,column=0,sticky='nsew');sy=ttk.Scrollbar(area,command=self.tree.yview);sy.grid(row=0,column=1,sticky='ns');self.tree.configure(yscrollcommand=sy.set);self.tree.bind('<Double-1>',lambda e:self.activate());self.tree.bind('<Return>',lambda e:self.activate())
        nav=ttk.Frame(frame);nav.pack(fill='x');self.button(nav,'←',lambda:self.turn(-1));self.button(nav,'→',lambda:self.turn(1));ttk.Label(nav,textvariable=self.status).pack(side='left',padx=8);self.button(nav,'Открыть книгу / папку',self.activate,side='right');self.button(nav,'Читать',self.preview,side='right');self.button(nav,'Каталог TXT',self.catalog);self.button(nav,'Конвертация',self.convert)
        audit=ttk.LabelFrame(frame,text='Проверка перенесённой библиотеки',padding=8);audit.pack(fill='x',pady=8);ttk.Label(audit,textvariable=self.audit_status,wraplength=950).pack(anchor='w');self.bar=ttk.Progressbar(audit,mode='determinate');self.bar.pack(fill='x',pady=4);row=ttk.Frame(audit);row.pack(fill='x');self.button(row,'Полная проверка SHA-256 + FB2',self.start_audit);self.button(row,'Отчёт проверки',self.report);self.stopbtn=ttk.Button(row,text='Остановить проверку',command=self.app.halt,takefocus=False);self.stopbtn.pack(side='left',padx=4);self.stopbtn.configure(state='disabled');ttk.Label(audit,text='Проверка только читает книги; отчёт сохраняется на ПК. Для сверки нужна рабочая база проекта.').pack(anchor='w',pady=3)
        after_owned(frame,150,self.poll)
    def button(self,parent,text,cmd,side='left'):
        b=ttk.Button(parent,text=text,command=cmd,takefocus=False);b.pack(side=side,padx=3);self.widgets.append(b);return b
    def permitted(self):return not(self.app.locked or self.busy)
    def controls(self):
        for w in self.widgets:w.configure(state='normal' if self.permitted() else 'disabled')
        self.stopbtn.configure(state='normal' if self.audit_busy and not self.app.locked and self.app.running else 'disabled')
    def pick(self):
        if not self.permitted():return
        p=filedialog.askdirectory(title=tr('Папка готовой библиотеки',self.app.locale.lang))
        if p:self.path.set(p);self.load_root()
    def use_destination(self):
        if not self.permitted():return
        self.path.set(self.app.dst.get());self.load_root()
    def load_root(self):
        if not self.permitted():return
        try:
            if not self.path.get().strip():raise ValueError('Укажите папку')
            p=Path(self.path.get()).resolve()
            if not p.is_dir():raise ValueError('Папка недоступна')
            self.root=self.folder=p;self.query.set('');self.refresh()
        except Exception as e:self.status.set(str(e))
    def task(self,fn,callback):
        self.busy=True;self.controls();self.status.set('Чтение…')
        def run():
            try:self.jobs.put((callback,True,fn()))
            except Exception as e:self.jobs.put((callback,False,str(e)))
        threading.Thread(target=run,daemon=True).start()
    def poll(self):
        try:
            callback,ok,data=self.jobs.get_nowait();self.busy=False;self.controls()
            if ok:callback(data)
            else:self.status.set(data)
        except queue.Empty:pass
        after_owned(self.frame,150,self.poll)
    def refresh(self):
        if not self.permitted() or not self.folder:return
        p=self.folder;root=self.root;self.location.set(str(p));self.page=0
        def read():
            if p!=root:checked_path(root,p.relative_to(root))
            out=[]
            with os.scandir(p) as it:
                for e in it:
                    try:
                        ep=Path(e.path)
                        if is_link(ep):continue
                        if e.is_dir(follow_symlinks=False):out.append((e.name,ep,True,None))
                        elif supported(ep) and e.is_file(follow_symlinks=False):out.append((e.name,ep,False,e.stat(follow_symlinks=False).st_size))
                    except OSError:continue
            return sorted(out,key=lambda x:(not x[2],x[0].casefold()))
        self.task(read,self.show_entries)
    def show_entries(self,entries):self.entries=entries;self.page=0;self.filter()
    def filter(self):
        if not self.permitted():return
        self.page=0;self.render()
    def render(self):
        q=self.query.get().strip().casefold();data=[x for x in self.entries if q in x[0].casefold()];self.page=max(0,min(self.page,max(0,(len(data)-1)//500)));start=self.page*500
        self.tree.delete(*self.tree.get_children());self.paths={}
        for n,(name,p,d,size) in enumerate(data[start:start+500]):
            iid=str(n);self.paths[iid]=(p,d);self.tree.insert('','end',iid=iid,text=name,values=('Папка' if d else ('FB2.ZIP' if p.name.lower().endswith('.fb2.zip') else p.suffix.upper().lstrip('.')),'—' if size is None else f'{size/1024:,.1f} КиБ'))
        self.status.set(f'{len(data):,} элементов · {start+1 if data else 0}–{min(start+500,len(data))}')
    def turn(self,n):
        if self.permitted():self.page+=n;self.render()
    def up(self):
        if self.permitted() and self.folder and self.folder!=self.root:self.folder=self.folder.parent;self.query.set('');self.refresh()
    def search_catalog(self):
        if not self.permitted() or not self.root:return
        q=self.query.get().strip().casefold();root=self.root;state=self.app.current_state or self.app.workdir()
        if not q:self.status.set('Введите имя автора, серии или книги');return
        def read():
            with contextlib.closing(ro(state/'state.sqlite3')) as db:
                cfg=dict(db.execute('SELECT k,v FROM config'))
                if Path(cfg.get('destination','')).resolve()!=root:raise ValueError('Выберите назначение проекта для поиска по базе')
                db.create_function('fold',1,lambda s:(s or '').casefold());out=[]
                for rel,size in db.execute('SELECT path,size FROM exports WHERE instr(fold(path),?)>0 ORDER BY path LIMIT 501',(q,)):
                    try:
                        p=checked_path(root,rel)
                        if p.is_file():out.append((rel,p,False,size))
                    except (OSError,ValueError):continue
                return out
        def show(data):self.entries=data[:500];self.page=0;self.render();self.location.set('Поиск по зарегистрированным записанным книгам');self.status.set(self.status.get()+(' · первые 500; уточните запрос' if len(data)>500 else ''))
        self.task(read,show)
    def selected(self):
        s=self.tree.selection()
        if not s:return None
        p,d=self.paths[s[0]];return checked_path(self.root,p.relative_to(self.root)),d
    def activate(self):
        if not self.permitted():return
        try:
            sel=self.selected()
            if not sel:return
            p,d=sel
            if d:self.folder=p;self.query.set('');self.refresh()
            elif p.is_file():
                if os.name=='nt':os.startfile(str(p))
                else:subprocess.Popen(['xdg-open',str(p)])
        except Exception as e:messagebox.showerror('Открытие книги',str(e)+'\nПри отсутствии программы для FB2 используйте предпросмотр или установите читалку.',parent=self.frame)
    def export_reader(self):
        if not self.permitted() or self.app.running or not self.root:return
        lang=self.app.locale.lang
        L=lambda ru,en: en if lang=='en' else ru
        try:
            source=self.root
            selected=[self.paths[i][0].relative_to(source).as_posix() for i in self.tree.selection()]
            if not selected and self.folder: selected=[self.folder.relative_to(source).as_posix()]
            target=filedialog.askdirectory(title=L('Папка назначения на внешнем носителе','Destination folder on external drive'),parent=self.frame)
            if not target:return
            dialog=tk.Toplevel(self.frame);dialog.title(L('Настройки экспорта','Export settings'));dialog.transient(self.frame.winfo_toplevel());dialog.grab_set()
            ttk.Label(dialog,text=L('Источник: ','Source: ')+str(source),wraplength=800).pack(anchor='w',padx=10)
            ttk.Label(dialog,text=L('Назначение: ','Destination: ')+str(Path(target).resolve()),wraplength=800).pack(anchor='w',padx=10)
            ttk.Label(dialog,text=L('Выбрано объектов: ','Selected objects: ')+str(len(selected))).pack(anchor='w',padx=10)
            ttk.Label(dialog,text='\n'.join(selected[:5])+(' …' if len(selected)>5 else ''),wraplength=650).pack(anchor='w',padx=10)
            ttk.Label(dialog,text=L('Основные форматы: архивы FB2, FB2 и FB2.ZIP. Межформатная конвертация — только текст; возможны потери. PDF: высокий риск, без OCR.','Core formats: FB2 archives, FB2 and FB2.ZIP. Interformat conversion is text-only; loss is possible. PDF: high risk, no OCR.'),wraplength=650).pack(padx=10,pady=8)
            opts=('FB2','FB2.ZIP','EPUB','PDF');variables={};warnings={};skip=L('Не экспортировать','Skip');repack=L('Повторное сжатие ZIP','Repack ZIP')
            def update(*args):
                for old,var in variables.items():
                    new=var.get();risk=old!=new and new not in (skip,repack) and not {old,new}<={'FB2','FB2.ZIP'}
                    warnings[old].set(L('Высокий риск: PDF, только текст','High risk: PDF, text only') if risk and old=='PDF' else L('Риск потерь: только текст','Loss risk: text only') if risk else L('Без межформатной конвертации','No interformat conversion'))
            for old in opts:
                row=ttk.Frame(dialog);row.pack(fill='x',padx=10,pady=3);ttk.Label(row,text=old,width=10).pack(side='left');v=tk.StringVar(value=old);variables[old]=v;ttk.Combobox(row,textvariable=v,values=(*opts,skip,*((repack,) if old=='FB2.ZIP' else ())),state='readonly',width=24).pack(side='left');warnings[old]=tk.StringVar();ttk.Label(row,textvariable=warnings[old]).pack(side='left',padx=6)
            for v in variables.values():v.trace_add('write',update)
            update();structure=tk.StringVar(value='full');fallback=tk.BooleanVar(value=False);levelvar=tk.StringVar(value='6');reservevar=tk.StringVar(value='128');whole=tk.BooleanVar(value=False)
            ttk.Checkbutton(dialog,text=L('Вся библиотека','Entire library'),variable=whole).pack(anchor='w',padx=10)
            for val,ru,en in [('full','Полное дерево библиотеки','Full library tree'),('relative','Дерево выбранных каталогов','Selected trees'),('flat','Без каталогов','Flat')]:ttk.Radiobutton(dialog,text=L(ru,en),variable=structure,value=val).pack(anchor='w',padx=10)
            ttk.Checkbutton(dialog,text=L('При ошибке конвертации копировать оригинальный формат','Copy original format on conversion failure'),variable=fallback).pack(anchor='w',padx=10)
            row=ttk.Frame(dialog);row.pack(fill='x',padx=10);ttk.Label(row,text=L('Сжатие / резерв МиБ','Compression / reserve MiB')).pack(side='left');ttk.Combobox(row,textvariable=levelvar,values=('1','6','9'),state='readonly',width=4).pack(side='left');ttk.Entry(row,textvariable=reservevar,width=9).pack(side='left')
            accepted=[]
            ttk.Button(dialog,text=L('Планирование','Plan'),command=lambda:(accepted.append(True),dialog.destroy())).pack(pady=8)
            self.frame.wait_window(dialog)
            if not accepted:return
            mapping={k:('SKIP' if v.get()==skip else 'REPACK' if v.get()==repack else v.get()) for k,v in variables.items()};level=int(levelvar.get());reserve=int(reservevar.get())
            if reserve<0:raise ValueError('Invalid reserve / Неверный резерв')
            if whole.get():selected=['.']
            if any(k!=v and v not in ('SKIP','REPACK') and not {k,v}<={'FB2','FB2.ZIP'} for k,v in mapping.items()):
                if not messagebox.askyesno(L('Риск потерь','Loss risk'),L('Конвертация сохраняет только извлечённый текст. Возможны потери иллюстраций, структуры, метаданных и текста PDF. Продолжить?','Conversion preserves extracted text only. Images, structure, metadata and PDF text may be lost. Continue?'),parent=self.frame):return
            layout=structure.get();keep=fallback.get()
            from reader_export416 import plan_export,execute_export
            from engine import Stop
            def tick():
                if self.app.stop.is_set():raise Stop()
            def planned(plan):
                n={k:sum(e.status==k for e in plan.entries) for k in ('missing','same','conflict','error')}
                msg=L(f"Новых: {n['missing']}; совпадают: {n['same']}; конфликтов: {n['conflict']}\nНужно: {plan.allocated:,} Б + резерв {plan.reserve:,} Б\nСвободно: {plan.free:,} Б\nКонфликты пропускаются. Оригиналы сохраняются. Начать?",f"New: {n['missing']}; identical: {n['same']}; conflicts: {n['conflict']}\nRequired: {plan.allocated:,} B + reserve {plan.reserve:,} B\nFree: {plan.free:,} B\nConflicts are skipped. Originals retained. Start?")
                msg=str(plan.source)+' → '+str(plan.destination)+'\n'+L('Пример итогового пути: ','Example output path: ')+(str(plan.destination/plan.entries[0].target) if plan.entries else '—')+'\n'+msg+L(f"\nОшибок конвертации: {sum(bool(e.error) for e in plan.entries)}",f"\nConversion errors: {sum(bool(e.error) for e in plan.entries)}")
                if messagebox.askyesno(L('Сохранить план TXT','Save TXT plan'),L('Сохранить полный список путей и ошибок?','Save all paths and errors?'),parent=self.frame):
                    report=filedialog.asksaveasfilename(parent=self.frame,defaultextension='.txt')
                    if report:
                        from reader_export416 import write_plan
                        try:write_plan(plan,report,lang)
                        except Exception as exc:messagebox.showerror('TXT',str(exc),parent=self.frame)
                if messagebox.askyesno(L('План экспорта','Export plan'),msg,parent=self.frame):
                    def done(r):self.status.set(L(f"Скопировано: {r['copied']}; совпадают: {r['same']}; конфликты: {r['conflict']}",f"Copied: {r['copied']}; identical: {r['same']}; conflicts: {r['conflict']}"))
                    self.frame.after_idle(lambda:self.app.aux_task(L('Экспорт на внешний носитель / читалку','Export to external drive / e-reader'),lambda:execute_export(plan,tick=tick),done))
            self.app.aux_task(L('План экспорта','Export plan'),lambda:plan_export(source,target,selected,mapping=mapping,structure=layout,fallback=keep,level=level,reserve=reserve*1024**2,tick=tick),planned)
        except Exception as e:self.status.set(str(e))
    def convert(self):
        if not self.permitted() or self.app.running:return
        try:
            sel=self.selected()
            if not sel or sel[1]:return
            p=sel[0];zipped=p.name.lower().endswith('.fb2.zip')
            from textconvert48 import convert_text, WARNING
            choice=messagebox.askyesnocancel(tr('Режим конвертации',self.app.locale.lang),tr('Основные форматы: архивы FB2, FB2 и FB2.ZIP.\nДа — обратимое сжатие FB2.\nНет — дополнительный экспорт текста (с потерями).',self.app.locale.lang),parent=self.frame)
            if choice is None:return
            if not choice:
                target='epub' if p.suffix.lower() not in ('.epub','.pdf') else 'fb2'
                if p.suffix.lower()=='.pdf':
                    target=simpledialog.askstring(tr('Высокий риск PDF',self.app.locale.lang),tr('Только текст, высокий риск ошибок. Формат: fb2 или epub',self.app.locale.lang),initialvalue='fb2',parent=self.frame)
                    if target not in ('fb2','epub'):return
                if not messagebox.askyesno(tr('Экспорт только текста',self.app.locale.lang),tr(WARNING,self.app.locale.lang),parent=self.frame):return
                output=filedialog.asksaveasfilename(parent=self.frame,defaultextension='.'+target,initialfile=p.stem+'.'+target)
                if not output:return
                out=Path(output).resolve()
                if out.suffix.lower()!='.'+target or out.is_relative_to(self.root):raise ValueError('Выберите нужное расширение вне библиотеки')
                self.task(lambda:convert_text(p,out),lambda r:self.status.set(f'Извлечённый текст совпал: {r[0]} символов. Оформление не проверено.'))
                return
            if not zipped and p.suffix.lower()!='.fb2':raise ValueError('Обратимое сжатие доступно только для FB2')
            output=filedialog.asksaveasfilename(title=tr('FB2 ↔ FB2.ZIP: без потерь, оригинал сохраняется',self.app.locale.lang),initialfile=p.name[:-4] if zipped else p.name+'.zip',defaultextension='.fb2' if zipped else '.fb2.zip')
            if not output:return
            out=Path(output).resolve()
            if out.is_relative_to(self.root):raise ValueError('Сохраните результат вне управляемой библиотеки, чтобы не нарушить её реестр.')
            level=6 if zipped else simpledialog.askinteger(tr('Сжатие',self.app.locale.lang),tr('Уровень 1, 6 или 9 (6 — рекомендуемый)',self.app.locale.lang),initialvalue=6,minvalue=1,maxvalue=9,parent=self.frame)
            if level is None:return
            from conversion41 import convert
            self.task(lambda:convert(p,out,level),lambda r:self.status.set(f'Проверено SHA-256: {r[0]} · {r[1]:,} байт'))
        except Exception as e:self.status.set(str(e))
    def catalog(self):
        if not self.permitted() or not self.root:return
        if self.app.running:self.status.set('Сначала завершите запись');return
        output=filedialog.asksaveasfilename(initialfile='Library catalog.txt' if self.app.locale.lang=='en' else 'Каталог библиотеки.txt',defaultextension='.txt',filetypes=[('TXT','*.txt')])
        lang=self.app.locale.lang
        if output:self.task(lambda:write_catalog(self.root,output,lang=lang),lambda r:self.status.set(f'Каталог: {r[0]:,} книг, {r[1]:,} байт'))
    def preview(self):
        if not self.permitted():return
        try:
            sel=self.selected()
            if not sel or sel[1]:return
            p=sel[0]
            self.open_reader(p)
        except Exception as e:self.status.set(str(e))
    def personal(self):
        if not self.permitted():return
        from reader_extra415 import personal_dialog
        personal_dialog(self.frame,self.app.reader_store_path,self.open_reader,self.app.locale.lang)
    def open_reader(self,p,profile='Основной',expected=None):
        if not self.permitted():return
        from reader41 import Book
        from reader_ui41 import show
        def check(book):
            if expected is not None and book.id!=expected:
                if hasattr(book,'close'):book.close()
                raise ValueError('Book content changed; open it from the filesystem browser.')
            return book
        if p.suffix.lower()=='.epub':
            from formats47 import EpubBook
            self.task(lambda:check(EpubBook(p)),lambda book:show(self.frame,book,p,self.app.reader_store_path,self.app.locale.lang,profile))
        elif p.suffix.lower()=='.pdf':
            from formats47 import PdfBook
            from pdf_ui47 import show_pdf
            self.task(lambda:check(PdfBook(p)),lambda book:show_pdf(self.frame,book,self.app.reader_store_path,self.app.locale.lang,profile))
        else:self.task(lambda:check(Book(p)),lambda book:show(self.frame,book,p,self.app.reader_store_path,self.app.locale.lang,profile))
    def start_audit(self):
        if not self.permitted():return
        if self.app.running:self.audit_status.set('Сначала остановите текущую обработку.');return
        root=self.root or Path(self.app.dst.get() or '.').resolve();state=self.app.current_state or self.app.workdir();reserve=self.app.reserve_gb.get()*10**9
        if not (state/'state.sqlite3').is_file():self.audit_status.set('Рабочая база не найдена. Импортируйте проект.');return
        def launch():
            from engine import Stop
            def tick():
                if self.app.stop.is_set():raise Stop()
            self.audit_busy=True;self.audit_status.set('Проверка начата…')
            self.app.aux_task('Проверка библиотеки',lambda:audit_project(root,state,tick,lambda *a:self.app.q.put(('progress',a)),reserve),self.result)
            self.app.prog.mode='verify'
        self.app.confirm('Проверка библиотеки','Прочитать все записанные книги и сверить с планом? Файлы не изменяются.',launch)
    def progress(self,phase,n,total,detail):
        if phase.startswith('Проверка'):
            if not total:self.bar.configure(mode='indeterminate');self.bar.start(80)
            else:self.bar.stop();self.bar.configure(mode='determinate')
            self.audit_status.set(f'{phase}: {n:,}'+(f' / {total:,}' if total else '')+' · '+detail[:180]);self.bar['value']=min(100,100*n/total) if total else 0
    def result(self,r):
        self.audit_busy=False;self.controls();self.bar.stop();self.bar.configure(mode='determinate');self.bar['value']=100;self.audit_status.set(f"Проверено {r['verified']:,}; исправно {r['ok']:,}; отсутствует {r['missing']:,}; повреждено {r['damaged']:,}; не записано {r['pending']:,}; незарегистрированных FB2 {r['unregistered']:,}; замечаний {r['issues']:,}.")
    def report(self):
        if not self.permitted():return
        p=(self.app.current_state or self.app.workdir())/'verification.csv'
        if p.is_file():self.app.open_path(p)
        else:self.audit_status.set('Отчёт ещё не создан.')
