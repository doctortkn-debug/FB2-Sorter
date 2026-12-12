# -*- coding: utf-8 -*-
from ui_timers427 import after_owned, cancel_owned
import os,sys,json,threading,queue,traceback,subprocess,time,datetime,ctypes,shutil,collections,contextlib
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from engine import Engine,Stop,Blocked,GB,LIMIT,RESERVE,SERIES_DEFAULT,sha,EXCLUDED
from migration import import_project,diagnostic_export,read_diagnostic,ro
from error_export import export_errors
from library_tab import LibraryTab
from selective_ui431 import SelectiveTab
from locale410 import Locale, tr
from performance44 import budget, NAMES, PROFILES, AUTO, MANUAL
from disk_monitor import Monitor, forecast as disk_forecast, append_csv as append_disk_csv
from dashboard import LABELS,label,catalog_stats,read_catalog,volume_info,duration,Progress
try:import psutil
except ImportError:psutil=None
LEGACY_BASE=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'FB2 Sorter v3.5'
BASE=LEGACY_BASE.with_name('FB2 Sorter v4.1-preview');BASE.mkdir(parents=True,exist_ok=True)
SETTINGS=BASE/'settings.json';SERIES_FILE=BASE/'межавторские_серии.txt'
if not SERIES_FILE.exists():
    old_series=LEGACY_BASE/'межавторские_серии.txt'
    if old_series.exists():shutil.copyfile(old_series,SERIES_FILE)
    else:SERIES_FILE.write_text('\n'.join(SERIES_DEFAULT)+'\n',encoding='utf-8')
MODES={'Создание библиотеки':'create','Обновление библиотеки':'update','Продолжение проекта':'update','Только анализ':'analyze','Пересчёт плана':'replan','Проверка библиотеки':'verify'}

def atomic_json(path,data):
    p=path.with_suffix('.tmp');p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(p,path)

class App:
    def __init__(self,root):
        self.reader_store_path=BASE/'reader.sqlite3';self.root=root;root.title('FB2 Sorter v4.1 RC3');root.geometry(f'{min(1240,root.winfo_screenwidth()-40)}x{min(930,root.winfo_screenheight()-90)}');root.minsize(1000,760)
        self.q=queue.Queue();self.stop=threading.Event();self.pause=threading.Event();self.thread=None;self.closing=False;self.locked=False;self.dialog=None;self.prog=Progress();self.metrics={};self.plan={};self.running=False;self.last_log=0;self.last_book_error='';self.scan_samples=collections.deque();self.last_metrics_time=0;self.last_io=(0,0);self.io_rate=(0,0);self.current_state=None;self.volume=None;self.catalog_path=None
        try:self.legacy_settings=json.loads((LEGACY_BASE/'settings.json').read_text(encoding='utf-8'))
        except Exception:self.legacy_settings={}
        try:self.settings=json.loads(SETTINGS.read_text(encoding='utf-8'))
        except Exception:
            self.settings={k:v for k,v in self.legacy_settings.items() if k not in ('state','projects','mode','excluded','russian_only')};self.settings['mode']='Только анализ'
        self.stage_unknown=False;self.disk_monitor=Monitor();self.disk_history=collections.deque(maxlen=3600);self.disk_last_sample=0;self.disk_last_log=0;self.disk_sample=None;self.disk_window=None;self.disk_run_paths=None;self.disk_projection=None;self.disk_log_warned=False;self.system_cpu=None;self.system_ram=None;self.import_path=None;self.allow_new=False if not SETTINGS.exists() else bool(self.settings.get('allow_new',False));self.aux_running=False;self.aux_callback=None
        self.russian_only=tk.BooleanVar(value=self.settings.get('russian_only',False));self.limit_gb=tk.IntVar(value=self.settings.get('limit_gb',0));self.reserve_gb=tk.IntVar(value=self.settings.get('reserve_gb',5));self.quality_profile=tk.StringVar(value=self.settings.get('quality_profile','auto'));self.analysis_cluster=tk.IntVar(value=self.settings.get('analysis_cluster',4096));self.buffer_mib=tk.IntVar(value=self.settings.get("buffer_mib",int(self.settings.get("buffer_gib",8)*1024)));self.performance_profile=tk.StringVar(value=self.settings.get("performance_profile",AUTO));self.max_level=tk.IntVar(value=self.settings.get('max_level',5));self.review_languages=tk.BooleanVar(value=self.settings.get('review_languages',True));self.retry_errors=tk.BooleanVar(value=False);self.output_format=tk.StringVar(value=self.settings.get("output_format","fb2"));self.zip_level=tk.IntVar(value=self.settings.get("zip_level",6));self.write_batch=tk.IntVar(value=self.settings.get("write_batch",1))
        self.excluded=set(self.settings.get('excluded',[]));self.profiles=self.settings.get('profiles',{});self.projects=self.settings.get('projects',{});self.history=collections.deque(maxlen=300);self.cat=json.loads((Path(__file__).parent/'catalog.json').read_text(encoding='utf-8'))
        self.src=tk.StringVar(value=self.settings.get('src',''));self.dst=tk.StringVar(value=self.settings.get('dst',''));self.idx=tk.StringVar(value=self.settings.get('idx',''));self.state=tk.StringVar(value=self.settings.get('state',''));self.mode=tk.StringVar(value=self.settings.get('mode','Только анализ'));self.workers=tk.IntVar(value=self.settings.get('workers_v32',min(14,os.cpu_count() or 4)));self.theme=tk.StringVar(value=self.settings.get('theme','Системная'));self.keepawake=tk.BooleanVar(value=self.settings.get('keepawake',True))
        if self.mode.get() not in MODES:self.mode.set('Только анализ')
        if self.legacy_settings.get('excluded'):self.profiles.setdefault('Прежние фильтры v3.5',{'genres':self.legacy_settings['excluded'],'russian_only':bool(self.legacy_settings.get('russian_only',False))})
        if self.settings.get('geometry'):
            try:root.geometry(self.settings['geometry'])
            except tk.TclError:pass
        self.style=ttk.Style(root);self.apply_theme();self.inputs=[];self.vars={};self.stage=tk.StringVar(value='Готово к запуску');self.detail=tk.StringVar(value='Выберите исходные архивы и конечную папку.');self.status=tk.StringVar(value='Ожидание');self.cat_status=tk.StringVar();self.disk_status=tk.StringVar(value='Диск не проверен')
        self.tabs=ttk.Notebook(root);self.tabs.pack(fill='both',expand=True);main=ttk.Frame(self.tabs,padding=10);self.tabs.add(main,text='Обработка');lib=ttk.Frame(self.tabs,padding=10);self.tabs.add(lib,text='Библиотека');self.library_tab=LibraryTab(self,lib);individual=ttk.Frame(self.tabs,padding=10);self.tabs.add(individual,text="Перенос отдельных книг");self.selective_tab=SelectiveTab(self,individual);self.tabs.bind('<<NotebookTabChanged>>',lambda e:self.library_tab.use_destination() if self.tabs.select()==str(lib) and self.library_tab.root is None and self.library_tab.permitted() and Path(self.dst.get() or '.').is_dir() and self.dst.get() else None);main.columnconfigure((0,1,2),weight=1,uniform='col');main.rowconfigure(4,weight=1)
        head=ttk.Frame(main);head.grid(row=0,column=0,columnspan=3,sticky='ew');ttk.Label(head,text='FB2 Sorter v4.1 RC3',font=('Segoe UI',20,'bold')).pack(side='left');ttk.Label(head,textvariable=self.status).pack(side='right')
        paths=ttk.LabelFrame(main,text='Источник и накопитель',padding=6);paths.grid(row=1,column=0,columnspan=3,sticky='ew',pady=4);paths.columnconfigure(1,weight=1)
        for i,(name,var,kind) in enumerate([('Источник',self.src,'dir'),('Назначение',self.dst,'dir'),('INPX (необязательно)',self.idx,'file')]):
            ttk.Label(paths,text=name).grid(row=i,column=0,sticky='w',padx=3,pady=2);e=ttk.Entry(paths,textvariable=var);e.grid(row=i,column=1,sticky='ew',padx=4);b=ttk.Button(paths,text='Обзор…',command=lambda v=var,k=kind:self.pick(v,k),takefocus=False);b.grid(row=i,column=2);self.inputs.extend([e,b])
        self.mode_names=list(MODES);self.mode_display=tk.StringVar(value=self.mode.get());self.combo=ttk.Combobox(paths,textvariable=self.mode_display,values=list(MODES),state='readonly',width=28);self.combo.grid(row=3,column=1,sticky='w',padx=4,pady=3);ttk.Label(paths,text='Режим').grid(row=3,column=0,sticky='w');ttk.Label(paths,textvariable=self.cat_status).grid(row=3,column=1,sticky='e',padx=6);ttk.Label(paths,textvariable=self.disk_status).grid(row=4,column=0,columnspan=3,sticky='w')
        self.archive_scope=ttk.Label(paths,text='Разработано для архивов Флибусты и Либрусека (FB2). Совместимость с другими книжными архивами не проверена.',wraplength=900);self.archive_scope.grid(row=5,column=0,columnspan=3,sticky='w',pady=(3,0))
        self.destination_scope=ttk.Label(paths,text='Новая библиотека: отдельная пустая папка, не корень диска (возможны скрытые системные файлы). Обновление или продолжение: текущая папка библиотеки и прежняя рабочая база; ничего не удаляйте.',wraplength=900);self.destination_scope.grid(row=6,column=0,columnspan=3,sticky="w",pady=(3,0))
        progress=ttk.LabelFrame(main,text='Ход обработки',padding=8);progress.grid(row=2,column=0,columnspan=2,sticky='nsew',padx=(0,4),pady=4);progress.columnconfigure(0,weight=1);progress.columnconfigure(1,weight=1)
        ttk.Label(progress,textvariable=self.stage,font=('Segoe UI',12,'bold')).grid(row=0,column=0,columnspan=2,sticky='w');self.stagebar=ttk.Progressbar(progress,mode='determinate');self.stagebar.grid(row=1,column=0,columnspan=2,sticky='ew',pady=4);self.metric(progress,'stage_count','Текущий этап',2,0);self.metric(progress,'rate','Скорость этапа',2,1)
        ttk.Label(progress,text='Общий прогресс (условный)').grid(row=3,column=0,sticky='w');self.metric(progress,'overall','',3,1);self.overbar=ttk.Progressbar(progress,mode='determinate');self.overbar.grid(row=4,column=0,columnspan=2,sticky='ew',pady=4)
        for i,(k,t) in enumerate([('elapsed','Прошло'),('eta','Осталось до конца этапа'),('total_eta','До полного завершения ≈'),('finish','Окончание ≈')]):self.metric(progress,k,t,5+i//2,i%2)
        ttk.Label(progress,textvariable=self.detail,wraplength=620).grid(row=7,column=0,columnspan=2,sticky='w',pady=4)
        disk=ttk.LabelFrame(main,text='Накопитель и лимит',padding=8);disk.grid(row=2,column=2,sticky='nsew',pady=4);disk.columnconfigure(0,weight=1)
        for i,(k,t) in enumerate([('forecast','План / прогноз'),('capacity','Ёмкость / свободно'),('written','Записано в библиотеку'),('cluster','Размер кластера'),('reserve','Лимит / резерв')]):self.metric(disk,k,t,i,0)
        self.fillbar=ttk.Progressbar(disk,mode='determinate');self.fillbar.grid(row=5,column=0,sticky='ew',pady=4);self.disk_src_line=tk.StringVar(value='Источник: —');self.disk_dst_line=tk.StringVar(value='Назначение: —');self.disk_forecast_line=tk.StringVar(value='Занято / остаток после записи: —');ttk.Label(disk,textvariable=self.disk_src_line).grid(row=6,column=0,sticky='w');ttk.Label(disk,textvariable=self.disk_dst_line).grid(row=7,column=0,sticky='w');ttk.Label(disk,textvariable=self.disk_forecast_line,wraplength=335).grid(row=8,column=0,sticky='w');ttk.Button(disk,text='Монитор дисков · графики',command=self.open_disk_monitor,takefocus=False).grid(row=9,column=0,sticky='ew',pady=(3,0));self.graph=tk.Canvas(disk,height=36,highlightthickness=0,background='#e5e7eb');self.graph.grid(row=10,column=0,sticky='ew');self.disk_panel_parent=disk
        for col,(title,items) in enumerate([('Статистика книг',[('accepted','Принято'),('genre','Исключено: жанры'),('foreign','Исключено: язык'),('duplicates','Дубликаты (после плана)'),('error','Ошибки книг / архивов'),('preserved','Сохранено вне новых фильтров'),('patch','В плане: старых / к записи')]),('Экономия места',[('source_size','Объём учтённых FB2'),('genre_size','Жанровая фильтрация'),('foreign_size','Иностранные'),('image_size','Оптимизация (оценка с кластерами)'),('fs_size','Каталоги / служебные расходы'),('dedup_size','Дубликаты (логический объём)')]),('Производительность',[('cpu','CPU системы'),('ram','RAM всех процессов (RSS)'),('read','Декодировано FB2, МБ/с'),('write','Записано FB2, МБ/с'),('threads','Процессы / очередь'),('images','План: изображений / групп переводов'),('bottleneck','Состояние очереди')])]):
            p=ttk.LabelFrame(main,text=title,padding=6);p.grid(row=3,column=col,sticky='nsew',padx=(0,4) if col<2 else 0,pady=4);p.columnconfigure(0,weight=1)
            for i,(k,t) in enumerate(items):self.metric(p,k,t,i,0)
        logs=ttk.LabelFrame(main,text='Журнал событий (последние сообщения)',padding=4);logs.grid(row=4,column=0,columnspan=3,sticky='nsew',pady=4);logs.columnconfigure(0,weight=1);logs.rowconfigure(0,weight=1)
        self.log=tk.Text(logs,height=5,wrap='none',state='disabled',font=('Consolas',10));self.log.grid(row=0,column=0,sticky='nsew');sc=ttk.Scrollbar(logs,command=self.log.yview);sc.grid(row=0,column=1,sticky='ns');self.log.configure(yscrollcommand=sc.set)
        buttons=ttk.Frame(main);buttons.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(4,0));self.start=ttk.Button(buttons,text='Старт',command=self.launch,takefocus=False);self.pausebtn=ttk.Button(buttons,text='Пауза',command=self.toggle,takefocus=False);self.stopbtn=ttk.Button(buttons,text='Стоп',command=self.halt,takefocus=False);self.lockbtn=ttk.Button(buttons,text='Антикот: выкл.',command=self.lock_action,takefocus=False);self.filterbtn=ttk.Button(buttons,text='Фильтры',command=self.filters,takefocus=False);self.settingsbtn=ttk.Button(buttons,text='Настройки',command=self.options,takefocus=False)
        for b in (self.start,self.pausebtn,self.stopbtn,self.lockbtn,self.filterbtn,self.settingsbtn):b.pack(side='left',padx=(0,5))
        self.reportsbtn=ttk.Button(buttons,text='Отчёты / проект',command=self.open_reports,takefocus=False);self.reportsbtn.pack(side='right');ttk.Button(buttons,text='Поиск книг',command=self.preview,takefocus=False).pack(side='right',padx=4)
        self.locale=Locale(self);self.locale.collect(self.tabs);self.mode.trace_add('write',lambda *_:self.mode_display.set(tr(self.mode.get(),self.locale.lang)));self.combo.bind('<<ComboboxSelected>>',lambda e:self.mode.set(self.mode_names[self.combo.current()]) if self.combo.current()>=0 else None);self.language=tk.StringVar(value=self.locale.lang);self.language_buttons=[ttk.Radiobutton(head,text=t,value=v,variable=self.language,command=self.change_language) for t,v in [('РУС','ru'),('ENG','en')]];[b.pack(side='right',padx=2) for b in reversed(self.language_buttons)];self.locale.apply();root.protocol('WM_DELETE_WINDOW',self.close);root.bind('<Alt-F4>',lambda e:(self.close(),'break')[1]);self.controls();self.update_filter_label();self.set('reserve',f'{self.limit_gb.get() or "Авто"} / {self.reserve_gb.get()} ГБ');after_owned(root,200,self.poll);after_owned(root,1000,self.refresh);self.check_disk(quiet=True)
    def change_language(self):
        if self.running or self.locked:return
        self.locale.lang=self.language.get();self.locale.apply();self.update_filter_label();self.save()
    def metric(self,p,k,t,r,c):
        self.vars[k]=tk.StringVar(value='—');f=ttk.Frame(p);f.grid(row=r,column=c,sticky='ew',padx=3,pady=1)
        if t:ttk.Label(f,text=t).pack(side='left')
        ttk.Label(f,textvariable=self.vars[k],font=('Segoe UI',10,'bold')).pack(side='right')
    def set(self,k,v):self.vars[k].set(str(v))
    def apply_theme(self):
        if self.theme.get()=='Тёмная':
            self.style.theme_use('clam');self.style.configure('.',background='#232830',foreground='#e6e9ee',fieldbackground='#303640');self.style.configure('TEntry',fieldbackground='#303640',foreground='#e6e9ee');self.style.configure('Treeview',background='#303640',foreground='#e6e9ee',fieldbackground='#303640');self.root.configure(bg='#232830')
        else:
            self.style.theme_use('vista' if self.theme.get()=='Системная' and 'vista' in self.style.theme_names() else 'clam');self.style.configure('.',background='#f0f0f0',foreground='#202020',fieldbackground='white');self.style.configure('TEntry',fieldbackground='white',foreground='#202020');self.style.configure('Treeview',background='white',foreground='#202020',fieldbackground='white');self.root.configure(bg='#f0f0f0')
        self.style.configure('TButton',padding=(7,3));self.style.configure('TLabel',font=('Segoe UI',9));self.style.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'))
    def pick(self,v,kind):
        p=filedialog.askopenfilename(filetypes=[('INPX','*.inpx'),(tr('Все файлы',self.locale.lang),'*.*')]) if kind=='file' else filedialog.askdirectory()
        if p:v.set(p)
        if v is self.dst:self.check_disk(quiet=True)
    def logline(self,s):
        self.log.configure(state='normal');self.log.insert('end',datetime.datetime.now().strftime('%H:%M:%S')+'  '+s+'\n');n=int(self.log.index('end-1c').split('.')[0]);
        if n>1000:self.log.delete('1.0','101.0')
        self.log.see('end');self.log.configure(state='disabled')
    def open_path(self,p):
        try:
            if os.name=='nt':os.startfile(str(p))
            else:subprocess.Popen(['xdg-open',str(p)])
        except Exception as e:self.logline(str(e))
    def workdir(self):
        if self.state.get().strip():return Path(self.state.get()).resolve()
        ident=str(Path(self.src.get() or '.').resolve()).casefold()
        return BASE/'projects'/sha(ident.encode('utf-8'))[:20]
    def legacy_candidate(self,target):
        """Locate only a previous project with the same source; ambiguous matches are not guessed."""
        import sqlite3
        if (target/'state.sqlite3').exists():return None
        if self.import_path:return Path(self.import_path)
        if self.allow_new:return None
        legacy=self.legacy_settings;source=str(Path(self.src.get()).resolve()).casefold()
        preferred=[]
        if legacy.get('state'):preferred.append(Path(legacy['state']))
        if legacy.get('dst'):
            preferred.append(LEGACY_BASE/'projects'/sha(str(Path(legacy['dst']).resolve()).casefold().encode())[:20])
        mapped=[Path(x) for x in legacy.get('projects',{}).values() if isinstance(x,str)]
        dirs=preferred+mapped+list((LEGACY_BASE/'projects').glob('*'))
        candidates=[];seen=set()
        for p in dirs:
            p=p.resolve()
            if p in seen or not (p/'state.sqlite3').is_file():continue
            seen.add(p)
            try:
                with contextlib.closing(sqlite3.connect((p/'state.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)) as db:
                    r=db.execute("SELECT v FROM config WHERE k='source'").fetchone()
                    if r and str(Path(r[0]).resolve()).casefold()==source:candidates.append(p)
            except (sqlite3.Error,OSError):continue
        if len(candidates)==1:return candidates[0]
        if len(candidates)>1:
            for p in preferred:
                if p.resolve() in candidates:return p.resolve()
            raise ValueError('Найдено несколько прежних проектов для этого источника. Выберите нужный через Отчёты → Импорт проекта.')
        if legacy.get('src') and str(Path(legacy['src']).resolve()).casefold()==source and not self.allow_new:
            raise ValueError('Прежний проект не найден. Чтобы не повторять полный анализ, импортируйте state.sqlite3 через кнопку «Отчёты / проект».')
        return None
    def preview(self):
        if self.locked:return
        import sqlite3
        p=(self.current_state or self.workdir())/'state.sqlite3'
        if not p.exists():self.logline('Сначала импортируйте проект или выполните анализ.');return
        w=tk.Toplevel(self.root);w.title('Поиск по библиотеке');w.geometry('1100x620');f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True)
        q=tk.StringVar();status=tk.StringVar(value='Поиск по автору, названию, серии, переводчику, ID и запланированному пути.');top=ttk.Frame(f);top.pack(fill='x',pady=(0,8));ttk.Label(top,text=tr('Запрос',self.locale.lang)).pack(side='left');entry=ttk.Entry(top,textvariable=q);entry.pack(side='left',fill='x',expand=True,padx=6)
        body=ttk.Frame(f);body.pack(fill='both',expand=True);cols=('author','title','series','status','path');tree=ttk.Treeview(body,columns=cols,show='headings',selectmode='browse');tree.grid(row=0,column=0,sticky='nsew');body.columnconfigure(0,weight=1);body.rowconfigure(0,weight=1)
        for k,t,width in [('author','Автор',190),('title','Название',290),('series','Серия',180),('status','Решение',90),('path','Запланированный путь',500)]:tree.heading(k,text=t);tree.column(k,width=width,minwidth=70,stretch=False)
        sy=ttk.Scrollbar(body,orient='vertical',command=tree.yview);sy.grid(row=0,column=1,sticky='ns');sx=ttk.Scrollbar(body,orient='horizontal',command=tree.xview);sx.grid(row=1,column=0,sticky='ew');tree.configure(yscrollcommand=sy.set,xscrollcommand=sx.set);ttk.Label(f,textvariable=status,wraplength=1050).pack(anchor='w',pady=(6,0))
        details={};results=queue.Queue();busy=[False]
        def find():
            if busy[0]:return
            busy[0]=True;query=q.get().strip().casefold();status.set('Поиск…');searchbtn.configure(state='disabled')
            def run():
                try:
                    with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
                        db.row_factory=sqlite3.Row;db.create_function('fold',1,lambda s:(s or '').casefold())
                        if query:
                            terms=query.split();where=' AND '.join("instr(fold(b.meta||' '||b.source||' '||b.member||' '||b.status||' '||b.reason||' '||coalesce(p.path,'')),?)>0" for _ in terms)
                            data=db.execute('SELECT b.uid,b.meta,b.source,b.member,b.status,b.reason,p.path FROM books b LEFT JOIN plan p ON b.uid=p.uid WHERE '+where+' LIMIT 501',terms).fetchall()
                        else:data=db.execute('SELECT b.uid,b.meta,b.source,b.member,b.status,b.reason,p.path FROM plan p JOIN books b ON b.uid=p.uid ORDER BY p.path LIMIT 501').fetchall()
                        results.put((True,[dict(r) for r in data]))
                except Exception as e:results.put((False,str(e)))
            threading.Thread(target=run,daemon=True).start()
        def poll():
            if not w.winfo_exists():return
            try:ok,data=results.get_nowait()
            except queue.Empty:after_owned(w,100,poll);return
            busy[0]=False;searchbtn.configure(state='normal');tree.delete(*tree.get_children());details.clear()
            if not ok:status.set(data)
            else:
                for r in data[:500]:
                    m=json.loads(r['meta']);details[r['uid']]=dict(r,parsed=m);tree.insert('','end',iid=r['uid'],values=(m.get('author',''),m.get('title',''),m.get('series',''),r['status'],r.get('path') or '—'))
                status.set(f'Найдено: {len(data)}' if len(data)<=500 else 'Первые 500 совпадений; уточните запрос. Двойной щелчок — подробности.')
            after_owned(w,100,poll)
        def show(_=None):
            selected=tree.selection()
            if not selected:return
            d=details[selected[0]];m=d['parsed'];win=tk.Toplevel(w);win.title('Карточка книги');win.geometry('800x500');t=tk.Text(win,wrap='word');t.pack(fill='both',expand=True)
            fields=[('Автор',m.get('author')),('Все авторы',', '.join(m.get('authors',[]))),('Название',m.get('title')),('Серия',m.get('series')),('Номер',m.get('num')),('Переводчики',', '.join(m.get('translators',[]))),('Год',m.get('year')),('Язык в метаданных',m.get('lang')),('ID Флибусты',m.get('id')),('Исходный архив',d['source']),('FB2',d['member']),('Статус',d['status']),('Причина',d['reason']),('Запланированный путь',d.get('path')),('Исправления',json.dumps(m.get('_repair',[]),ensure_ascii=False))]
            t.insert('end','\n\n'.join(k+': '+str(v or '—') for k,v in fields));t.configure(state='disabled')
        searchbtn=ttk.Button(top,text=tr('Найти',self.locale.lang),command=find,takefocus=False);searchbtn.pack(side='left');tree.bind('<Double-1>',show);entry.bind('<Return>',lambda e:find());after_owned(w,100,poll);find()
    def open_reports(self):
        if self.locked:return
        w=tk.Toplevel(self.root);w.title(tr('Проект и диагностика',self.locale.lang));w.transient(self.root);w.lift();after_owned(w,100,w.lift);f=ttk.Frame(w,padding=18);f.pack(fill='both',expand=True);p=self.current_state or self.workdir()
        ttk.Label(f,text=tr('Рабочая папка',self.locale.lang),font=('Segoe UI',11,'bold')).pack(anchor='w');ttk.Label(f,text=str(p),wraplength=540).pack(anchor='w',pady=(0,8))
        def close_call(action,live=False):
            if self.locked or (self.running and not live):return
            w.destroy();action()
        def open_folder():
            if p.exists():self.open_path(p)
            else:self.logline('Рабочая папка ещё не создана.')
        actions=[('Открыть папку отчётов',open_folder),(tr('Импорт проекта — SQLite / ZIP / 7z',self.locale.lang),lambda:self.pick_import(False)),(tr('Импорт папки прежнего проекта',self.locale.lang),lambda:self.pick_import(True)),(tr('Открыть диагностический архив / JSON',self.locale.lang),self.view_diagnostic),(tr('Экспорт компактной сводки RC3',self.locale.lang),lambda:self.export_diagnostic('compact')),(tr('Экспорт краткой диагностики',self.locale.lang),lambda:self.export_diagnostic('short')),(tr('Экспорт полной диагностики (с books.csv)',self.locale.lang),lambda:self.export_diagnostic('full')),(tr('Экспорт забракованных FB2 (частями)',self.locale.lang),self.export_failed_books),(tr('Резервная копия проекта (с SQLite)',self.locale.lang),lambda:self.export_diagnostic('backup')),(tr('Обслуживание и переносимая копия',self.locale.lang),self.maintenance46),(tr('Новый независимый проект',self.locale.lang),self.new_project),('Инструкция README',lambda:self.open_path(Path(__file__).with_name('README_ENG.pdf' if self.locale.lang=='en' else 'README_RUS.pdf')))]
        for title,action in actions:ttk.Button(f,text=tr(title,self.locale.lang),command=lambda a=action,t=title:close_call(a,t in ('Открыть папку отчётов','Инструкция README')),state='disabled' if self.running and title not in ('Открыть папку отчётов','Инструкция README') else 'normal',takefocus=False).pack(fill='x',pady=3)
        ttk.Label(f,text=tr('Диагностика без SQLite не восстанавливает результаты анализа. Для продолжения проекта импортируйте state.sqlite3.',self.locale.lang),wraplength=540).pack(anchor='w',pady=(10,0))
    def maintenance46(self):
        from maintenance46 import snapshot, inventory, compare
        if self.running or self.locked:return
        root=Path(self.dst.get());state=self.current_state or self.workdir()
        w=tk.Toplevel(self.root);w.title(tr('Обслуживание библиотеки',self.locale.lang));w.transient(self.root)
        f=ttk.Frame(w,padding=12);f.pack(fill='both',expand=True)
        ttk.Label(f,text=tr('Без удаления или изменения книг. Реестр отражает текущее состояние, а не подтверждение оригинальности.',self.locale.lang),wraplength=460).pack()
        auto=tk.BooleanVar(value=self.settings.get('auto_snapshot',False))
        def toggle_auto():
            self.settings['auto_snapshot']=auto.get();self.save()
        ttk.Checkbutton(f,text=tr('Снимок после успешной проверки библиотеки',self.locale.lang),variable=auto,command=toggle_auto).pack(anchor='w',pady=4)
        def tick():
            if self.stop.is_set():raise Stop()
        def run(title,fn):
            w.destroy();self.aux_task(title,fn,lambda result:self.logline(str(result)))
        def snap():
            if not self.dst.get():return
            if messagebox.askyesno(tr('Резервирование',self.locale.lang),tr('Создать снимок проекта рядом с библиотекой в _FB2_Sorter? Включаются локальные закладки всех профилей.',self.locale.lang),parent=w):run('Снимок проекта',lambda:snapshot(root,state,self.reader_store_path,tick,self.backup_progress))
        def restore():
            from restore412 import restore_snapshot
            snapdir=filedialog.askdirectory(parent=w,title=tr('Папка снимка проекта',self.locale.lang))
            if not snapdir:return
            target=filedialog.askdirectory(parent=w,title=tr('Новая папка библиотеки',self.locale.lang))
            if not target:return
            dest=BASE/'projects'/('restore-'+str(time.time_ns()))
            msg=tr('Будут проверены все зарегистрированные книги. Создаётся отдельная база; текущий проект не переключается. Закройте другие программы, изменяющие библиотеку.',self.locale.lang)
            if messagebox.askyesno(tr('Восстановление проекта',self.locale.lang),msg,parent=w):
                run(tr('Восстановление проекта',self.locale.lang),lambda:restore_snapshot(snapdir,target,dest,tick,self.backup_progress,self.locale.lang))
        def bench():
            from benchmark412 import benchmark
            folder=filedialog.askdirectory(parent=w,title=tr('Папка для теста накопителя',self.locale.lang))
            if not folder:return
            managed=Path(self.dst.get()).resolve() if self.dst.get() else None
            source=Path(self.src.get()).resolve() if self.src.get() else None
            chosen=Path(folder).resolve()
            if any(chosen.is_relative_to(p) for p in (managed,source) if p):
                messagebox.showerror(tr('Тест накопителя',self.locale.lang),tr('Выберите папку вне книжных каталогов и источника',self.locale.lang),parent=w);return
            msg=tr('Записать и перечитать временный файл 64 МиБ? Результат чтения может учитывать кэш ОС. Тест не прогнозирует скорость создания библиотеки.',self.locale.lang)
            if messagebox.askyesno(tr('Тест накопителя',self.locale.lang),msg,parent=w):
                run(tr('Тест накопителя',self.locale.lang),lambda:benchmark(folder,64,tick=tick))
        def smart_diag():
            from tkinter import simpledialog
            from diagnostics413 import smart
            device=simpledialog.askstring('SMART',tr('Укажите устройство smartctl (например /dev/pd0). Не определяйте диск по букве тома. Требуется установленный smartmontools.',self.locale.lang),parent=w)
            if device:run('SMART',lambda:smart(device.strip()))
        def book_bench():
            from diagnostics413 import books_benchmark
            from tkinter import simpledialog
            files=filedialog.askopenfilenames(parent=w,title=tr('Выберите до 32 отдельных FB2 или FB2.ZIP',self.locale.lang),filetypes=[('FB2 / ZIP','*.fb2 *.fb2.zip')])
            if not files:return
            folder=filedialog.askdirectory(parent=w,title=tr('Папка для теста накопителя',self.locale.lang))
            if not folder:return
            chosen=Path(folder).resolve()
            if any(chosen.is_relative_to(Path(x).resolve()) for x in (self.dst.get(),self.src.get()) if x):
                messagebox.showerror('Benchmark',tr('Выберите папку вне книжных каталогов и источника',self.locale.lang),parent=w);return
            batch=simpledialog.askinteger('Benchmark',tr('Размер пакета SQLite: 1, 16 или 64',self.locale.lang),parent=w,initialvalue=1)
            if batch is None:return
            run(tr('Тест на книгах',self.locale.lang),lambda:books_benchmark(files,folder,batch=batch,tick=tick))
        def inv():
            if not self.dst.get():return
            p=filedialog.asksaveasfilename(parent=w,defaultextension='.sqlite3',initialfile='inventory.sqlite3')
            if p:run('Инвентаризация',lambda:inventory(root,p,tick))
        def comp():
            a=filedialog.askopenfilename(parent=w,title=tr('Первый реестр SQLite',self.locale.lang))
            if not a:return
            b=filedialog.askopenfilename(parent=w,title=tr('Второй реестр SQLite',self.locale.lang))
            if not b:return
            p=filedialog.asksaveasfilename(parent=w,defaultextension='.txt',initialfile='Сравнение.txt')
            if p:run('Сравнение реестров',lambda:compare(a,b,p,tick,lang=self.locale.lang))
        def sync():
            from sync49 import synchronize
            src=filedialog.askdirectory(parent=w,title=tr('Библиотека-источник',self.locale.lang))
            if not src:return
            dst=filedialog.askdirectory(parent=w,title=tr('Библиотека-копия (не рабочий проект)',self.locale.lang))
            if not dst:return
            managed=Path(self.dst.get()).resolve() if self.dst.get() else None
            dest=Path(dst).resolve()
            if managed and (dest.is_relative_to(managed) or managed.is_relative_to(dest)):
                messagebox.showerror('Синхронизация',tr('Назначение должно быть вне текущего рабочего проекта',self.locale.lang),parent=w);return
            manifest=filedialog.askopenfilename(parent=w,title=tr('Независимый реестр источника SQLite',self.locale.lang))
            if not manifest:return
            mode=messagebox.askyesnocancel('Синхронизация',tr('Да — копировать отсутствующие книги. Нет — только план. Отмена — выход. Существующие файлы не заменяются. Закройте другие программы, изменяющие обе библиотеки.',self.locale.lang),parent=w)
            if mode is None:return
            report=filedialog.asksaveasfilename(parent=w,defaultextension='.jsonl',initialfile='Синхронизация.jsonl')
            if report:run('Синхронизация',lambda:synchronize(src,dst,manifest,report,execute=mode,reserve=5_000_000_000,tick=tick))
        def extra():
            from additional48 import import_collection
            src=filedialog.askdirectory(parent=w,title=tr('Папка отдельных EPUB/PDF',self.locale.lang))
            if not src:return
            parent=filedialog.askdirectory(parent=w,title=tr('Родитель новой дополнительной коллекции',self.locale.lang))
            if not parent:return
            dest=Path(parent)/('Дополнительная коллекция-'+str(time.time_ns()))
            managed=Path(self.dst.get()).resolve() if self.dst.get() else None
            if managed and (dest.resolve().is_relative_to(managed) or managed.is_relative_to(dest.resolve())):
                messagebox.showerror(tr('Импорт',self.locale.lang),tr('Выберите место вне основной библиотеки',self.locale.lang),parent=w);return
            run('Дополнительный импорт EPUB/PDF',lambda:import_collection(src,dest,tick))
        for label,fn in [(tr('Дополнительный импорт EPUB/PDF (отдельная коллекция)',self.locale.lang),extra),(tr('Переносимый снимок проекта',self.locale.lang),snap),(tr('Восстановление проекта',self.locale.lang),restore),(tr('Тест накопителя',self.locale.lang),bench),(tr('Тест на книгах',self.locale.lang),book_bench),('SMART',smart_diag),(tr('Создать независимый реестр файлов',self.locale.lang),inv),(tr('Сравнить два реестра',self.locale.lang),comp),(tr('Односторонняя синхронизация / план',self.locale.lang),sync)]:ttk.Button(f,text=label,command=fn).pack(fill='x',pady=4)
    def aux_task(self,title,fn,callback):
        if self.running or self.locked:return
        self.aux_running=True;self.running=True;self.aux_callback=callback;self.stop.clear();self.pause.clear();self.prog=Progress();self.stage.set(title);self.detail.set('Исходные файлы не изменяются.');self.status.set('Работает · антикот включён' if self.locked else 'Работает');self.controls();self.stagebar['value']=0
        def run():
            try:self.q.put(('aux_done',fn()))
            except Stop:self.q.put(('aux_error','Операция остановлена.'))
            except Exception as e:self.q.put(('aux_error',str(e)))
        self.thread=threading.Thread(target=run,daemon=False);self.thread.start()
    def backup_progress(self,status,remaining,total):
        if self.stop.is_set():raise Stop()
        self.q.put(('progress',('Копирование SQLite',total-remaining,total,'Согласованный снимок рабочей базы')))
    def pick_import(self,folder=False):
        if self.locked or self.running:return
        p=filedialog.askdirectory(title=tr('Папка прежнего проекта',self.locale.lang)) if folder else filedialog.askopenfilename(title=tr('Рабочая база или архив проекта',self.locale.lang),filetypes=[(tr('Проект FB2 Sorter',self.locale.lang),'*.sqlite3 *.db *.zip *.7z'),(tr('Все файлы',self.locale.lang),'*.*')])
        if not p:return
        dest=BASE/'projects'/('import-'+str(time.time_ns()))
        def launch():
            def done(info):
                self.state.set(str(dest));self.current_state=dest;self.import_path=None;self.allow_new=False
                if info.get('source'):self.src.set(info['source'])
                if info.get('destination') and not self.dst.get().strip():self.dst.set(info['destination'])
                self.mode.set('Только анализ');self.save();self.logline('Импортирован проект '+info['version']+': '+str(sum(info['counts'].values()))+' записей. Исходная база не изменена.')
                # Preserve previous filters as a selectable profile; v4.0 starts unfiltered.
                with contextlib.closing(ro(dest/'state.sqlite3')) as db:
                    row=db.execute("SELECT v FROM config WHERE k='filters'").fetchone();lang=db.execute("SELECT v FROM config WHERE k='language_policy'").fetchone();idx=db.execute("SELECT v FROM config WHERE k='index'").fetchone()
                if row:self.profiles['Фильтры импортированного проекта']={'genres':json.loads(row[0]),'russian_only':not lang or lang[0]=='ru'};self.update_filter_label();self.logline('Прежние фильтры сохранены как профиль; текущий выбор не изменён.')
                if idx:
                    path=idx[0].rsplit(':',2)[0]
                    self.idx.set(path if Path(path).is_file() else '')
                self.save();self.check_disk(quiet=True)
            self.aux_task('Импорт проекта',lambda:import_project(p,dest,self.backup_progress),done)
        self.confirm('Импорт проекта','Создать отдельную копию рабочей базы? Исходный проект будет сохранён.',launch)
    def export_diagnostic(self,mode):
        if self.running or self.locked:return
        p=self.current_state or self.workdir()
        if not p.exists():self.logline('Нет проекта для экспорта.');return
        out=filedialog.asksaveasfilename(title=tr('Сохранить архив',self.locale.lang),defaultextension='.zip',initialfile='FB2_'+mode+'_'+time.strftime('%Y%m%d_%H%M')+'.zip',filetypes=[('ZIP','*.zip')])
        if not out:return
        self.confirm('Экспорт','Создать архив '+('с согласованной копией базы SQLite' if mode=='backup' else 'с отчётами, без рабочей базы SQLite')+'?',lambda:self.aux_task('Экспорт диагностики',lambda:diagnostic_export(p,out,mode,self.backup_progress),lambda val:self.logline('Сохранён архив: '+str(val))))
    def export_failed_books(self):
        if self.running or self.locked:return
        p=self.current_state or self.workdir();src=self.src.get()
        if not (p/'state.sqlite3').is_file():self.logline('Нет рабочей базы для извлечения ошибок.');return
        out=filedialog.askdirectory(title=tr('Папка для диагностических архивов забракованных FB2',self.locale.lang))
        if not out:return
        self.confirm('Экспорт ошибок','Извлечь исходные забракованные FB2 в отдельные ZIP? Исходники не меняются, ничего автоматически не загружается.',lambda:self.aux_task('Экспорт забракованных книг',lambda:export_errors(p,src,out,self.stop,lambda n,t,m:self.q.put(('progress',('Экспорт забракованных книг',n,t,m)))),lambda val:(self.logline('Архивы ошибок: '+str(val)),self.open_path(val))))
    def view_diagnostic(self):
        if self.running or self.locked:return
        p=filedialog.askopenfilename(title=tr('Диагностический архив или сводный JSON',self.locale.lang),filetypes=[(tr('Диагностика',self.locale.lang),'*.zip *.7z *.json'),(tr('Все файлы',self.locale.lang),'*.*')])
        if not p:return
        def show(data):
            w=tk.Toplevel(self.root);w.title(tr('Импорт диагностики — только чтение',self.locale.lang));w.geometry('850x580');f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True);ttk.Label(f,text=tr('Данные для просмотра. Рабочий проект не изменён.',self.locale.lang),wraplength=330).pack(anchor='w');t=tk.Text(f,wrap='word');t.pack(fill='both',expand=True,pady=6)
            summary=data.get('summary.json',[])
            if isinstance(summary,list):
                totals=collections.Counter();sizes=collections.Counter()
                for row in summary:totals[row.get('status','?')]+=row.get('books',0);sizes[row.get('status','?')]+=row.get('bytes') or 0
                t.insert('end','Сводка:\n'+'\n'.join(f'{k}: {n:,} книг; {sizes[k]/GB:.3f} ГБ' for k,n in totals.items())+'\n\n')
            for k,v in data.items():
                if k!='summary.json':t.insert('end',k+'\n'+json.dumps(v,ensure_ascii=False,indent=2)+'\n\n')
            t.configure(state='disabled')
        self.aux_task('Чтение диагностики',lambda:read_diagnostic(p),show)
    def new_project(self):
        def apply():
            self.allow_new=True;self.state.set(str(BASE/'projects'/('new-'+str(time.time_ns()))));self.current_state=None;self.import_path=None;self.excluded.clear();self.russian_only.set(False);self.update_filter_label();self.mode.set('Только анализ');self.save();self.logline('Выбран новый независимый проект. Старые проекты сохранены.')
        self.confirm('Новый проект','Создать отдельный проект без использования существующего анализа? Старые базы не удаляются.',apply)
    def save(self):
        atomic_json(SETTINGS,dict(auto_snapshot=self.settings.get('auto_snapshot',False),ui_language=self.locale.lang,write_batch=self.write_batch.get(),output_format=self.output_format.get(),zip_level=self.zip_level.get(),src=self.src.get(),dst=self.dst.get(),idx=self.idx.get(),state=self.state.get(),mode=self.mode.get(),workers_v32=self.workers.get(),workers=self.workers.get(),theme=self.theme.get(),keepawake=self.keepawake.get(),excluded=sorted(self.excluded),profiles=self.profiles,projects=self.projects,geometry=self.root.geometry(),russian_only=self.russian_only.get(),limit_gb=self.limit_gb.get(),reserve_gb=self.reserve_gb.get(),quality_profile=self.quality_profile.get(),analysis_cluster=self.analysis_cluster.get(),buffer_mib=self.buffer_mib.get(),performance_profile=self.performance_profile.get(),max_level=self.max_level.get(),review_languages=self.review_languages.get(),allow_new=self.allow_new))
    def confirm(self,title,msg,action,hold=False):
        if self.dialog is not None:return
        if not self.locked and not hold:
            action();return
        w=tk.Toplevel(self.root);self.dialog=w;w.title(tr(title,self.locale.lang));w.transient(self.root);w.resizable(False,False);w.grab_set();f=ttk.Frame(w,padding=18);f.pack(fill='both',expand=True);ttk.Label(f,text=tr(msg,self.locale.lang),wraplength=430,justify='left').pack(pady=(0,14));r=ttk.Frame(f);r.pack(fill='x');
        def cancel():
            self.dialog=None
            if timer[0]:cancel_owned(w,timer[0]);timer[0]=None
            w.destroy()
        def yes():cancel();action()
        ttk.Button(r,text=tr('Отмена',self.locale.lang),command=cancel,takefocus=False).pack(side='left');b=ttk.Button(r,text=tr('Подтвердить (3 с)',self.locale.lang),state='disabled',takefocus=False);b.pack(side='right');
        # Only a physical mouse release on the armed button can confirm. No Return/Space binding.
        armed=[False];pressed=[None];timer=[None]
        def activate():
            timer[0]=None
            if w.winfo_exists():armed[0]=True;b.configure(text=tr('Удерживать 3 с' if hold else 'Подтвердить мышью',self.locale.lang),state='normal')
        def release(e):
            if armed[0] and 0<=e.x<b.winfo_width() and 0<=e.y<b.winfo_height() and (not hold or (pressed[0] is not None and time.monotonic()-pressed[0]>=3)):yes()
            pressed[0]=None
            return 'break'
        b.bind('<ButtonPress-1>',lambda e:pressed.__setitem__(0,time.monotonic()) if armed[0] else None);b.bind('<ButtonRelease-1>',release);
        if hold:activate()
        else:timer[0]=after_owned(w,3000,activate)
        w.bind('<Escape>',lambda e:cancel());w.bind('<Return>',lambda e:'break');w.bind('<space>',lambda e:'break');w.protocol('WM_DELETE_WINDOW',cancel);w.focus_set()
    def controls(self):
        for w in self.inputs:w.configure(state='disabled' if self.running or self.locked else 'normal')
        self.combo.configure(state='disabled' if self.running or self.locked else 'readonly');self.start.configure(state='disabled' if self.running or self.locked else 'normal');self.pausebtn.configure(state='normal' if self.running and not self.locked and not self.aux_running else 'disabled',text=tr('Продолжить' if self.pause.is_set() else 'Пауза',self.locale.lang));self.stopbtn.configure(state='normal' if self.running and not self.locked else 'disabled');self.filterbtn.configure(state='disabled' if self.locked else 'normal');self.settingsbtn.configure(state='disabled' if self.locked or self.running else 'normal');self.lockbtn.configure(text=tr('Антикот: вкл.' if self.locked else 'Антикот: выкл.',self.locale.lang));self.reportsbtn.configure(state='disabled' if self.locked else 'normal');self.library_tab.controls();self.selective_tab.controls();[b.configure(state="disabled" if self.running or self.locked else "normal") for b in self.language_buttons]
    def lock_action(self):
        if not self.locked:
            self.locked=True;self.controls();
            if self.running:self.status.set('Работает · антикот включён')
            return
        self.confirm('Антикот','Разблокировать управление? Удерживайте кнопку мыши три секунды и отпустите её.',self.unlock,hold=True)
    def unlock(self):
        self.locked=False;self.controls()
        if self.running:self.status.set('Пауза' if self.pause.is_set() else 'Работает')
    def update_filter_label(self):self.cat_status.set(f'Genres: {len({label(x) for x in self.excluded})} excluded · {"RU + ?" if self.russian_only.get() else "All languages"}' if self.locale.lang=='en' else f'Жанров: {len({label(x) for x in self.excluded})} исключено · {"RU + ?" if self.russian_only.get() else "Все языки"}')
    def check_disk(self,quiet=False):
        if not self.dst.get().strip():return
        try:
            d=volume_info(self.dst.get());self.volume=d;self.disk_status.set(f"{d['fs']} · кластер {d['cluster']:,} Б · свободно {d['free']/GB:.1f} ГБ"+(' · крупный кластер' if d['cluster']>16384 else ''));self.set('capacity',f"{d['total']/GB:.1f} / {d['free']/GB:.1f} ГБ");self.set('cluster',f"{d['cluster']:,} Б");self.fillbar['value']=100*(d['total']-d['free'])/d['total']
            if not quiet:self.logline('Накопитель доступен. '+('exFAT: подходит Windows/macOS.' if d['fs'].lower()=='exfat' else 'Проверьте совместимость файловой системы с macOS.'))
        except Exception as e:self.disk_status.set('Диск недоступен: '+str(e));self.volume=None
    def launch(self):
        if self.running or self.locked or self.library_tab.busy:return
        self.confirm('Запуск','Начать выбранный режим? Исходные архивы не изменяются.',self.begin)
    def begin(self):
        try:
            mode=MODES[self.mode.get()];analysis=mode in ('analyze','replan')
            if not self.src.get().strip():raise ValueError('Укажите источник.')
            if not self.dst.get().strip():
                if not analysis:raise ValueError('Укажите назначение.')
                self.dst.set(str(Path.home()/'FB2_условное_назначение'))
            self.check_disk(quiet=True)
            if not analysis and not self.volume:raise ValueError('Накопитель недоступен.')
            if not Path(self.src.get()).is_dir():raise ValueError('Исходная папка недоступна.')
            if self.idx.get().strip() and not Path(self.idx.get()).is_file():
                if (self.workdir()/'state.sqlite3').exists() or self.legacy_settings:self.logline('Старый путь INPX недоступен: используется индекс из рабочей базы.');self.idx.set('')
                else:raise ValueError('INPX не найден.')
            limit=self.limit_gb.get()*GB or (self.volume['total'] if self.volume else LIMIT)
            if analysis:self.logline(f'Модельный план: {max(0,limit-self.reserve_gb.get()*GB)/GB:.1f} ГБ, кластер {self.analysis_cluster.get():,} Б. Фактическое свободное место проверяется перед записью.')
            elif self.volume['free']<self.reserve_gb.get()*GB:self.logline(f'Внимание: реальная запись ограничена свободным местом за вычетом {self.reserve_gb.get()} ГБ резерва.')
            if self.volume and self.volume['cluster']>16384:self.logline('Внимание: крупный кластер увеличивает расход места. Автоматического форматирования нет.')
            state=self.workdir();source=Path(self.src.get()).resolve();dest=Path(self.dst.get()).resolve();legacy=None
            if (state/'state.sqlite3').exists():
                with contextlib.closing(ro(state/'state.sqlite3')) as db:
                    v=db.execute("SELECT v FROM config WHERE k='version'").fetchone()
                if v and v[0] in ('3.0.0','3.1.0','3.2.0','3.3.0','3.4.0','3.5.0'):
                    legacy=state;state=BASE/'projects'/sha(str(source).casefold().encode())[:20];self.state.set(str(state))
                    if (state/'state.sqlite3').exists():legacy=None
            else:legacy=self.legacy_candidate(state)
            self.current_state=state
            self.disk_run_paths=(self.src.get(),self.dst.get());self.disk_last_log=0;self.disk_log_warned=False
            if source==dest or source in dest.parents or dest in source.parents:raise ValueError('Исходная и конечная папки не должны пересекаться.')
            if dest==state or dest in state.parents or source==state or source in state.parents:raise ValueError('Рабочая папка должна находиться вне папок книг.')
            if not analysis and os.name=='nt' and state.anchor.casefold()==dest.anchor.casefold():raise ValueError('Рабочую базу SQLite разместите на внутреннем накопителе, вне диска назначения.')
            series=[x.strip() for x in SERIES_FILE.read_text(encoding='utf-8-sig').splitlines() if x.strip() and not x.startswith('#')]
            if mode in ('verify','replan','update') and not (state/'state.sqlite3').exists() and not legacy:raise ValueError('Нет рабочей базы.')
            selected=budget(self.performance_profile.get(),self.workers.get(),self.buffer_mib.get());self.logline(f"Профиль: {selected.profile}; процессов: {selected.workers}; буфер: {selected.mib} МиБ (мягкий лимит)")
            args=dict(ui_language=self.locale.lang,write_batch=self.write_batch.get(),output_format=self.output_format.get(),zip_level=self.zip_level.get(),russian_only=self.russian_only.get(),limit=limit,reserve=self.reserve_gb.get()*GB,src=self.src.get(),dst=self.dst.get(),state=state,index=self.idx.get().strip() or None,workers=selected.workers,series=series,excluded={k:label(k) for k in self.excluded},analysis_cluster=self.analysis_cluster.get(),quality_profile=self.quality_profile.get(),max_level=self.max_level.get(),buffer_mib=selected.mib,retry_errors=self.retry_errors.get(),review_languages=self.review_languages.get(),analysis_mode=analysis)
            self.retry_errors.set(False);self.save();self.stop.clear();self.pause.clear();self.prog=Progress();self.prog.mode=mode;self.scan_samples.clear();self.last_book_error='';self.metrics={};self.plan={};self.last_io=(0,0);self.last_metrics_time=0;self.io_rate=(0,0);self.running=True;self.status.set('Работает · антикот включён' if self.locked else 'Работает');self.controls();self.set('threads',selected.workers);self.stagebar['value']=0;self.overbar['value']=0
            for k in ('forecast','duplicates','image_size','fs_size','dedup_size','preserved','images','patch'):self.set(k,'—')
            awake=self.keepawake.get();auto_snapshot=self.settings.get("auto_snapshot",False)
            def run():
                try:
                    if awake and os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
                    if legacy and not (state/'state.sqlite3').exists():
                        self.q.put(('progress',('Импорт проекта',0,0,'Создание отдельной копии базы '+str(legacy))))
                        info=import_project(legacy,state,self.backup_progress)
                        self.q.put(('progress',('Импорт проекта',1,1,f"Сохранено {sum(info['counts'].values()):,} записей; старая версия не изменена")))
                    engine=Engine(**args,stop=self.stop,pause=self.pause,notify=lambda *x:self.q.put(('progress',x)),metrics=lambda x:self.q.put(('metrics',x)));res=engine.run(mode)
                    verification=res.get('verification',res)
                    if auto_snapshot and verification.get('complete') and verification.get('issues')==0:
                        from maintenance46 import snapshot
                        try:
                            self.q.put(('progress',('Резервирование',0,0,'Снимок после проверки')))
                            res['auto_snapshot']=snapshot(dest,state,self.reader_store_path,engine.tick,self.backup_progress)
                        except Exception as e:res['auto_snapshot_error']=str(e)
                    self.q.put(('done',res))
                except Stop:self.q.put(('stopped','Остановлено. Прогресс сохранён.'))
                except Blocked as e:self.q.put(('blocked',str(e)))
                except Exception as e:
                    try:state.mkdir(parents=True,exist_ok=True);(state/'last_error.txt').write_text(traceback.format_exc(),encoding='utf-8')
                    except OSError:pass
                    self.q.put(('error',str(e)))
                finally:
                    if awake and os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
            self.thread=threading.Thread(target=run,daemon=False);self.thread.start()
        except Exception as e:self.logline(str(e));self.status.set('Не запущено');self.running=False;self.locked=False;self.controls()
    def toggle(self):
        if self.locked or not self.running:return
        self.confirm('Управление','Продолжить обработку?' if self.pause.is_set() else 'Приостановить после текущей операции?',self.do_toggle)
    def do_toggle(self):
        if self.pause.is_set():self.pause.clear();self.prog.pause(False);self.status.set('Работает')
        else:self.pause.set();self.prog.pause(True);self.status.set('Пауза запрошена')
        self.controls()
    def halt(self):
        if self.running and not self.locked:self.confirm('Остановка','Остановить обработку? Прогресс будет сохранён.',self.do_halt)
    def do_halt(self):self.stop.set();self.pause.clear();self.prog.pause(False);self.status.set('Остановка после текущей операции…')
    def close(self):
        if self.locked:self.logline('Закрытие заблокировано режимом «Антикот». Сначала разблокируйте.');return
        self.confirm('Выход','Закрыть FB2 Sorter? Текущая операция будет завершена безопасно.',self.do_close)
    def do_close(self):
        self.save()
        if self.running:self.closing=True;self.do_halt()
        else:self.disk_monitor.close();self.root.destroy()
    def update_stagebar(self,n,total):
        if total:
            if self.stage_unknown:self.stagebar.stop();self.stagebar.configure(mode='determinate');self.stage_unknown=False
            self.stagebar['value']=min(100,100*n/total)
        elif not self.stage_unknown:
            self.stagebar.configure(mode='indeterminate');self.stagebar.start(80);self.stage_unknown=True
    def poll(self):
        try:
            # Bound work per tick, keeping interface responsive even if a large archive emits many events.
            for _ in range(500):
                tag,val=self.q.get_nowait()
                if tag=='progress':
                    phase,n,total,detail=val;self.library_tab.progress(phase,n,total,detail);old=self.prog.phase;self.prog.update(phase,n,total);self.stage.set(phase);self.detail.set(detail[:250]);self.update_stagebar(n,total);self.set('stage_count',f'{n:,} / {total:,} · {min(100,100*n/total):.2f}%' if total else f'{n:,}');now=time.monotonic()
                    if old!=phase or now-self.last_log>=2:self.logline(phase+': '+detail[:500]);self.last_log=now
                elif tag=='metrics':
                    if 'plan' in val:self.plan=val['plan']
                    else:
                        now=time.monotonic();a=(val.get('read_bytes',0),val.get('written_bytes',0));dt=now-self.last_metrics_time
                        if self.last_metrics_time and dt>0:self.io_rate=tuple(max(0,(x-y)/dt/1e6) for x,y in zip(a,self.last_io))
                        self.last_io=a;self.last_metrics_time=now;self.metrics.update(val)
                        if self.prog.phase=='Анализ книг':
                            self.scan_samples.append((self.prog.active(),val.get('new_done',0)))
                            while len(self.scan_samples)>2 and self.scan_samples[-1][0]-self.scan_samples[1][0]>60:self.scan_samples.popleft()
                        err=val.get('last_error','')
                        if err and err!=self.last_book_error:self.logline('Ошибка: '+err);self.last_book_error=err
                elif tag in ('aux_done','aux_error'):
                    self.running=False;self.locked=False;self.aux_running=False;self.controls();self.prog.pause(True)
                    self.status.set('Готово' if tag=='aux_done' else 'Ошибка');self.stage.set(self.status.get());self.detail.set('См. журнал.');self.update_stagebar(1 if tag=='aux_done' else 0,1)
                    if tag=='aux_done':
                        try:
                            if self.aux_callback:self.aux_callback(val)
                        except Exception as e:self.logline(str(e));self.status.set('Ошибка отображения результата')
                    else:
                        self.logline(str(val));self.detail.set(str(val)[:250])
                        if self.library_tab.audit_busy:self.library_tab.audit_busy=False;self.library_tab.bar.stop();self.library_tab.bar.configure(mode='determinate');self.library_tab.audit_status.set('Проверка не завершена: '+str(val));self.library_tab.controls();self.selective_tab.controls();[b.configure(state="disabled" if self.running or self.locked else "normal") for b in self.language_buttons]
                    self.aux_callback=None
                else:
                    self.running=False;self.locked=False;self.controls();self.prog.pause(True)
                    if tag=='done':
                        plan=val.get('plan',val);verification=val.get('verification',val)
                        if 'estimated' in plan:self.plan=plan
                        if verification.get('complete'):self.library_tab.result(verification)
                        issues=verification.get('issues',0);feasible=plan.get('feasible',True);self.status.set('Завершено' if not issues and feasible and not plan.get('historical_books',0) and not self.metrics.get('error',[0,0])[0] and not self.metrics.get('archive_errors',0) else 'Завершено с замечаниями');self.stage.set(self.status.get());self.update_stagebar(1,1);self.overbar['value']=100;self.set('overall','100%');self.detail.set((f'Проверка: {issues} проблем. ' if 'issues' in verification else 'Анализ завершён. ')+('План не помещается.' if not feasible else 'См. отчёты.'));self.logline(json.dumps(val,ensure_ascii=False)[:1000])
                        if val.get('auto_snapshot_error'):
                            self.logline('Snapshot failed / Ошибка снимка: '+val['auto_snapshot_error']);self.status.set('Завершено с замечаниями')
                        elif val.get('auto_snapshot'):self.logline('Snapshot / Снимок: '+val['auto_snapshot'])
                        if plan.get('historical_books',0) and 'verification' in val:
                            report=(self.current_state or self.workdir())/'Исчезнувшие и изменённые книги.txt'
                            if messagebox.askyesno('Исторические экземпляры',f"Сохранено прежних экземпляров: {plan['historical_books']}. Ни один не удалён. Открыть отчёт?",parent=self.root):self.open_path(report)
                    else:
                        self.update_stagebar(0,1);self.status.set('Остановлено' if tag=='stopped' else 'Обработка не завершена');self.stage.set(self.status.get());self.detail.set(val[:250]);self.logline(val)
                        self.library_tab.bar.stop();self.library_tab.bar.configure(mode='determinate');self.library_tab.audit_status.set('Операция не завершена; прежний отчёт проверки не обновлён.')
        except queue.Empty:pass
        if self.closing and (not self.thread or not self.thread.is_alive()):self.disk_monitor.close();self.root.destroy();return
        after_owned(self.root,200,self.poll)
    def refresh(self):
        if self.running:
            p=self.prog;self.set('elapsed',duration(p.active()));r=p.rate();eta=p.remaining();approx,final=p.total_remaining()
            if p.phase=='Анализ книг':
                # Cached records advance the count, but not the measured processing speed.
                r=0;eta=None
                if len(self.scan_samples)>=2:
                    a,b=self.scan_samples[0],self.scan_samples[-1];dt=b[0]-a[0]
                    if dt>=2:r=max(0,(b[1]-a[1])/dt)
                    if r and p.total:eta=max(0,p.total-p.n)/r
                approx,final=eta,False
            if self.pause.is_set():eta=approx=None;r=0
            unit='книг/с' if p.phase.startswith(('Анализ книг','Запись','Проверка')) else 'ед./с'
            self.set('rate',f'{r:.1f} {unit}' if r else '—');self.set('eta',duration(eta));overall=p.overall();self.overbar['value']=overall;self.set('overall',f'{overall:.1f}%')
            self.set('total_eta',duration(approx) if final else ('≥ '+duration(approx) if approx is not None else '—'));self.set('finish',(datetime.datetime.now()+datetime.timedelta(seconds=approx)).strftime('%d.%m %H:%M') if final and approx is not None else 'Пока неизвестно')
        m=self.metrics;plan=self.plan
        for k,key in [('accepted','keep'),('genre','genre'),('foreign','foreign'),('error','error')]:self.set(k,f"{m.get(key,[0,0])[0]:,}" if m else '—')
        for k,key in [('genre_size','genre'),('foreign_size','foreign')]:self.set(k,f"{m.get(key,[0,0])[1]/GB:.2f} ГБ" if m else '—')
        if m:self.set('error',f"{m.get('error',[0,0])[0]:,} / {m.get('archive_errors',0):,}")
        self.set('source_size',f"{sum(m.get(k,[0,0])[1] for k in ('keep','genre','foreign','error'))/GB:.2f} ГБ" if m else '—');self.set('written',f"{m.get('exported_bytes',0)/GB:.2f} ГБ" if m else '—')
        if plan:
            self.set('forecast',f"{plan['estimated']/GB:.3f} ГБ · {'OK' if plan['feasible'] else 'НЕ помещается'}"+(' (модель)' if plan.get('hypothetical') else ''));self.set('duplicates',f"{plan['duplicates']:,}");self.set('image_size',f"{(plan['baseline']-plan['estimated'])/GB:.3f} ГБ");self.set('fs_size',f"{plan['directory_overhead']/GB:.3f} ГБ");self.set('dedup_size',f"{plan.get('dedup_bytes',0)/GB:.3f} ГБ");self.set('preserved',f"{plan.get('preserved_excluded',0):,}");self.set('patch',f"{plan.get('existing_books',0):,} / {plan.get('new_books',0):,}");self.set('images',f"{plan.get('optimized_images',0):,} / {plan.get('translation_groups',0):,}")
        elif m and m.get('scan_total') and m.get('scan_done'):
            self.set('forecast',f"~{m.get('keep',[0,0])[1]/GB*m['scan_total']/m['scan_done']:.1f} ГБ до дедупл.")
        if psutil:
            self.system_cpu=psutil.cpu_percent();self.system_ram=psutil.virtual_memory().percent;self.set('cpu',f'{self.system_cpu:.0f}%')
            root=psutil.Process();rss=root.memory_info().rss
            for child in root.children(recursive=True):
                try:rss+=child.memory_info().rss
                except (psutil.NoSuchProcess,psutil.AccessDenied):pass
            self.set('ram',f'{rss/GB:.2f} ГБ')
        if self.running:
            self.set('threads',f'{m.get("pending_count",0)} в пуле / {m.get("queue_count",0)} задач')
            phase=m.get('reader_phase','');waiting=m.get('queue_count',0)==0;label_='Мало свободной RAM' if m.get('memory_pressure') else 'MD5 (чтение)' if waiting and phase.startswith('MD5') else 'Ожидание чтения' if waiting and phase.startswith('Чтение ') else f'{m.get("queue_bytes",0)/1e6:.0f}/{m.get("queue_cap",0)/1e6:.0f} МБ'
            self.set('bottleneck',label_ if self.prog.phase in ('Анализ книг','Запись книг') else '—')
        live=self.running and not self.pause.is_set() and time.monotonic()-self.last_metrics_time<8;self.set('read',f'{self.io_rate[0] if live else 0:.1f} МБ/с');self.set('write',f'{self.io_rate[1] if live else 0:.1f} МБ/с');self.refresh_disks();after_owned(self.root,1000,self.refresh)
    @staticmethod
    def disk_number(v,div=1,suffix='',digits=1):
        return '—' if v is None else f'{v/div:.{digits}f}{suffix}'
    def refresh_disks(self):
        paths=(self.src.get(),self.dst.get());self.disk_monitor.set_paths(*paths);snap=self.disk_monitor.latest()
        if not snap:return
        now,src,dst=snap
        if (src['path'],dst['path'])!=paths or time.monotonic()-now>10:
            self.disk_src_line.set('Источник: ожидание данных');self.disk_dst_line.set('Назначение: ожидание данных');self.disk_forecast_line.set('Прогноз: —');return
        if now==self.disk_last_sample:return
        self.disk_last_sample=now;self.disk_sample=snap
        n=self.disk_number
        self.disk_src_line.set(f"{src.get('volume') or 'Источник'}: чт. {n(src['read_bps'],1e6,' МБ/с')} · {n(src['busy_pct'],1,'%',0)}")
        self.disk_dst_line.set(f"{dst.get('volume') or 'Назначение'}: зап. {n(dst['write_bps'],1e6,' МБ/с')} · {n(dst['busy_pct'],1,'%',0)}")
        total,free=dst['total'],dst['free'];projection=None;m=self.metrics;plan=self.plan
        if total is not None and total>0:
            if dst.get('cluster') is not None:self.volume=dict(dst)
            self.set('capacity',f'{total/GB:.1f} / {free/GB:.1f} ГБ');self.fillbar['value']=100*(total-free)/total
            if self.disk_run_paths==paths and plan.get('estimated') is not None and m.get('exported_cluster',plan.get('cluster'))==plan.get('cluster') and dst.get('cluster')==plan.get('cluster'):
                projection=disk_forecast(total,free,plan['estimated'],m.get('exported_allocated',0))
            self.disk_forecast_line.set(f'Занято {(total-free)/GB:.1f} ГБ · после записи '+(f"{projection['after']/GB:.1f} ГБ" if projection else '—'))
            # A negative forecast is possible and must not be displayed as free space.
            if projection and projection['after']<0:self.disk_forecast_line.set(f"Не хватит ≈ {-projection['after']/GB:.2f} ГБ")
            elif projection and projection['after']<self.reserve_gb.get()*GB:self.disk_forecast_line.set(f"Остаток ≈ {projection['after']/GB:.2f} ГБ · ниже резерва")
            if dst.get('cluster') is not None:
                self.volume=dict(dst);self.set('cluster',f"{dst['cluster']:,} Б");self.disk_status.set(f"{dst.get('fs','—')} · кластер {dst['cluster']:,} Б · свободно {free/GB:.1f} ГБ")
        else:
            self.volume=None;self.set('capacity','Недоступно');self.set('cluster','—');self.fillbar['value']=0;self.disk_forecast_line.set('Назначение недоступно');self.disk_status.set('Диск назначения недоступен')
        self.disk_projection=projection
        if self.running and not self.aux_running:
            hint=self.disk_hint(src,dst)
            if hint.startswith('Вероятно:'):self.set('bottleneck',hint.replace('Вероятно: ','',1))
        if self.disk_history and self.disk_history[-1][1:3]!=paths:self.disk_history.clear()
        self.disk_history.append((now,*paths,src,dst,self.system_cpu,self.system_ram));self.draw_disk_graph(self.graph,'speed',300)
        if self.running and not self.aux_running and self.current_state and (self.current_state/'state.sqlite3').is_file() and now-self.disk_last_log>=5:
            self.disk_last_log=now;hint=self.disk_hint(src,dst)
            telemetry=dict(m,system_ram_pct=self.system_ram,books_per_s=self.prog.rate() if self.prog.phase=='Запись книг' and not self.pause.is_set() else None,decoded_bps=self.io_rate[0]*1e6 if time.monotonic()-self.last_metrics_time<8 else None,export_bps=self.io_rate[1]*1e6 if time.monotonic()-self.last_metrics_time<8 else None,reserve_bytes=self.reserve_gb.get()*GB)
            try:append_disk_csv(self.current_state/'disk_performance.csv',self.prog.phase,src,dst,telemetry,projection,self.system_cpu,hint)
            except OSError as e:
                if not self.disk_log_warned:self.logline('Телеметрия дисков недоступна: '+str(e));self.disk_log_warned=True
        if self.disk_window and self.disk_window.winfo_exists():self.update_disk_window()
    def disk_hint(self,src,dst):
        m=self.metrics;cpu=self.system_cpu;sb=src.get('busy_pct');db=dst.get('busy_pct');phase=self.prog.phase
        if not self.running or self.pause.is_set():return 'Нет активной обработки'
        if m.get('memory_pressure'):return 'Вероятно: недостаток доступной RAM'
        if phase.startswith('Запись') and db is not None and db>=90:return 'Вероятно: целевой накопитель'
        if sb is not None and sb>=90 and cpu is not None and cpu<70 and phase.startswith(('Анализ','Запись')):return 'Вероятно: исходный накопитель'
        if cpu is not None and cpu>=90:return 'Вероятно: CPU'
        if phase.startswith(('Анализ','Запись')) and not m.get('queue_count') and m.get('pending_count',0)<m.get('workers',self.workers.get()):return 'Очередь не заполнена; причина не подтверждена'
        return 'Ограничение не установлено'
    def open_disk_monitor(self):
        # Read-only view is safe even with the anticat lock active.
        if self.disk_window and self.disk_window.winfo_exists():self.disk_window.destroy();self.disk_window=None;return
        f=ttk.Frame(self.disk_panel_parent,padding=4);self.disk_window=f;f.grid(row=11,column=0,sticky='ew')
        self.disk_detail_vars=[]
        for title in ('Исходный накопитель','Целевой накопитель'):
            box=ttk.LabelFrame(f,text=title,padding=6);box.pack(fill='x',pady=3);v=tk.StringVar(value='Нет данных');ttk.Label(box,textvariable=v,justify='left',wraplength=330).pack(anchor='w');self.disk_detail_vars.append(v)
        self.disk_detail_capacity=tk.StringVar();ttk.Label(f,textvariable=self.disk_detail_capacity,wraplength=330,justify='left').pack(anchor='w',pady=4)
        self.disk_detail_hint=tk.StringVar();ttk.Label(f,textvariable=self.disk_detail_hint).pack(anchor='w')
        controls=ttk.Frame(f);controls.pack(fill='x',pady=5);self.disk_chart_mode=tk.StringVar(value='Скорость');self.disk_chart_span=tk.StringVar(value='5')
        for label,var,choices in [('Показатели',self.disk_chart_mode,('Скорость','Активность','Задержка','CPU / RAM')),('Минут',self.disk_chart_span,('5','15','60'))]:
            ttk.Label(controls,text=label).pack(side='left',padx=4);c=ttk.Combobox(controls,textvariable=var,values=choices,state='readonly',width=12);c.pack(side='left');c.bind('<<ComboboxSelected>>',lambda e:self.update_disk_window())
        self.disk_canvas=tk.Canvas(f,height=85,highlightthickness=0);self.disk_canvas.pack(fill='both',expand=True);self.disk_canvas.bind('<Configure>',lambda e:self.update_disk_window());ttk.Label(f,text=tr('Счётчики системы включают операции других программ; — = недоступно.',self.locale.lang)).pack(anchor='w');self.update_disk_window()
    def update_disk_window(self):
        if not self.disk_sample or not self.disk_window or not self.disk_window.winfo_exists():return
        _,src,dst=self.disk_sample;n=self.disk_number
        for v,d in zip(self.disk_detail_vars,(src,dst)):
            scope=('физический диск '+str(d.get('physical')) if d.get('scope')=='physical' else 'логический том' if d.get('scope')=='logical' else 'счётчики недоступны')
            v.set(f"{d['path']} · {scope}\nЧтение {n(d['read_bps'],1e6,' МБ/с')} | Запись {n(d['write_bps'],1e6,' МБ/с')} | Активность {n(d['busy_pct'],1,'%',0)}\nЗадержка чт./зап. {n(d['read_ms'],1,' мс')} / {n(d['write_ms'],1,' мс')} | Очередь {n(d['queue'])}")
        p=self.disk_projection;m=self.metrics
        self.disk_detail_capacity.set(f"Ёмкость {n(dst['total'],GB,' ГБ',2)} · свободно {n(dst['free'],GB,' ГБ',2)}\nЗаписано книг по базе: {m.get('exported','—')} · логический объём {n(m.get('exported_bytes'),GB,' ГБ',2)}\n"+(f"Осталось выделить ≈ {p['remaining']/GB:.2f} ГБ · прогноз свободного {p['after']/GB:.2f} ГБ\nПрочее и расходы ФС (оценка) {p['other_estimate']/GB:.2f} ГБ" if p else 'Прогноз недоступен до расчёта плана для этого диска и кластера.'))
        shared=src.get('physical') is not None and src['physical']==dst.get('physical')
        self.disk_detail_hint.set(self.disk_hint(src,dst)+(' · Один физический диск: общая нагрузка' if shared else ''))
        mode={'Скорость':'speed','Активность':'busy','Задержка':'latency','CPU / RAM':'cpu'}[self.disk_chart_mode.get()];self.draw_disk_graph(self.disk_canvas,mode,int(self.disk_chart_span.get())*60)
    def draw_disk_graph(self,c,mode,span):
        c.delete('all');w=max(20,c.winfo_width());h=max(20,c.winfo_height());dark=self.theme.get()=='Тёмная';c.configure(background='#303640' if dark else '#e5e7eb');fg='#aab4c2' if dark else '#515965';end=time.monotonic();rows=[r for r in self.disk_history if end-r[0]<=span]
        get={'speed':lambda r:(r[3]['read_bps'],r[4]['write_bps']),'busy':lambda r:(r[3]['busy_pct'],r[4]['busy_pct']),'latency':lambda r:(r[3]['read_ms'],r[4]['write_ms']),'cpu':lambda r:(r[5],r[6])}[mode];div=1e6 if mode=='speed' else 1
        scale=100 if mode in ('busy','cpu') else max(1,max((x/div for r in rows for x in get(r) if x is not None),default=1));top=13;bottom=h-4
        # At most one polyline segment per uninterrupted run, not one Tk object per sample.
        for i,color in enumerate(('#3d86c6','#4a9e77')):
            pts=[];prev=None
            def draw_segment():
                if len(pts)>=4:c.create_line(*pts,fill=color,width=2)
                elif len(pts)==2:c.create_oval(pts[0]-1,pts[1]-1,pts[0]+1,pts[1]+1,fill=color,outline=color)
            for r in rows:
                val=get(r)[i]
                if val is None or (prev is not None and r[0]-prev>=5):draw_segment();pts=[];prev=None
                if val is None:continue
                x=w-3-(end-r[0])*(w-6)/span;y=bottom-max(1,bottom-top)*min(1,val/div/scale);pts.extend((x,y));prev=r[0]
            draw_segment()
        unit='МБ/с' if mode=='speed' else 'мс' if mode=='latency' else '%';legend='Чтение источника / запись назначения' if mode in ('speed','latency') else 'Источник / назначение' if mode=='busy' else 'CPU / RAM системы';c.create_text(4,3,anchor='nw',text=f'{scale:.0f} {unit}',fill=fg,font=('Segoe UI',8));c.create_text(w-4,3,anchor='ne',text=legend,fill=fg,font=('Segoe UI',8))
        if not any(x is not None for r in rows for x in get(r)):c.create_text(w/2,h/2,text='Счётчики недоступны',fill=fg,font=('Segoe UI',8))
    def filters(self):
        if self.locked:return
        T=lambda s:tr(s,self.locale.lang)
        w=tk.Toplevel(self.root);w.title(T('Жанровые фильтры'));w.geometry('870x660');w.transient(self.root);f=ttk.Frame(w,padding=10);f.pack(fill='both',expand=True);f.rowconfigure(3,weight=1);f.columnconfigure(0,weight=1)
        selected=set(self.excluded);ru=tk.BooleanVar(value=self.russian_only.get());cat=[self.cat];search=tk.StringVar();msg=tk.StringVar();show=tk.StringVar(value=T('Все'));group=tk.StringVar(value=T('Все группы'));profile=tk.StringVar(value='');sort=['name'];counts={}
        def rebuild_counts():
            counts.clear()
            for codes,n,b in cat[0]['groups']:
                for k in codes or ['__no_genre__']:
                    a=counts.setdefault(k,[0,0]);a[0]+=n;a[1]+=b
        rebuild_counts();top=ttk.Frame(f);top.grid(row=0,column=0,sticky='ew');top.columnconfigure(0,weight=1);ttk.Entry(top,textvariable=search).grid(row=0,column=0,sticky='ew');ttk.Combobox(top,textvariable=show,values=[T(x) for x in ['Все','Исключённые','Сохраняемые']],state='readonly',width=16).grid(row=0,column=1,padx=4);ttk.Combobox(top,textvariable=group,values=[T(x) for x in ['Все группы','Фантастика и фэнтези','Проза','Детективы','Любовные романы','Приключения','Детские','Наука','Религия','Компьютеры','Дом и быт','Справочники и учебники','Поэзия и драматургия','Прочие']],state='readonly',width=24).grid(row=0,column=2,padx=4)
        ttk.Label(f,textvariable=msg,wraplength=830).grid(row=1,column=0,sticky='w',pady=5);ttk.Label(f,text=T('Щелчок по галочке, двойной щелчок по строке или кнопки внизу меняют отметку. Объёмы по INPX, не по фактическому тексту.')).grid(row=2,column=0,sticky='w')
        tree=ttk.Treeview(f,columns=('flag','name','code','count','size'),show='headings',selectmode='extended');tree.grid(row=3,column=0,sticky='nsew');sc=ttk.Scrollbar(f,command=tree.yview);sc.grid(row=3,column=1,sticky='ns');tree.configure(yscrollcommand=sc.set)
        def category(k):
            if k.startswith(('sf','fantasy','russian_fantasy','asian_fantasy','slavic_fantasy','historical_fantasy','adventure_fantasy','dark_fantasy','fairy_fantasy','everyday_fantasy','magic_school','dystopian','utopia','hronoopera','boyar_anime','popadancy','foreign_sf')):return 'Фантастика и фэнтези'
            if k.startswith(('prose','literature_','foreign_prose','epistolary','gothic','tale_chivalry')) or k in ('story','great_story'):return 'Проза'
            if k.startswith(('det','thriller')):return 'Детективы'
            if k.startswith('love'):return 'Любовные романы'
            if k.startswith(('adv','travel_notes')):return 'Приключения'
            if k.startswith(('child','foreign_children')):return 'Детские'
            if k.startswith(('sci','science')):return 'Наука'
            if k.startswith(('religion','astrology')):return 'Религия'
            if k.startswith(('comp','tbg_computers')) and k!='computer_translation':return 'Компьютеры'
            if k.startswith(('home','family','auto_regulations')):return 'Дом и быт'
            if k.startswith(('ref','tbg','geo_guides')):return 'Справочники и учебники'
            if k.startswith(('poetry','poem','lyrics','song_poetry','drama','comedy','tragedy','vaudeville')):return 'Поэзия и драматургия'
            return 'Прочие'
        def render(*_):
            tree.delete(*tree.get_children());q=search.get().casefold();allcodes=set(cat[0]['codes'])|set(EXCLUDED)|selected|{'__no_genre__'}
            rows=sorted(allcodes,key=lambda k:(-counts.get(k,[0,0])[0] if sort[0]=='count' else -counts.get(k,[0,0])[1] if sort[0]=='size' else label(k).casefold(),k))
            for k in rows:
                if (group.get()!=T('Все группы') and T(category(k))!=group.get()) or q not in (T(label(k))+' '+label(k)+' '+k).casefold() or (show.get()==T('Исключённые') and k not in selected) or (show.get()==T('Сохраняемые') and k in selected):continue
                n,b=counts.get(k,[0,0]);tree.insert('','end',iid=k,values=('☑' if k in selected else '☐',T(label(k)),k,f'{n:,}',f'{b/GB:.3f}'))
            n,b,x,y=catalog_stats(cat[0],selected);msg.set(f"INPX Russian entries only: {cat[0]['name']} · {n:,} entries. Excluded {x:,} / {y/GB:.3f} GB; remaining {n-x:,} / {(b-y)/GB:.3f} GB (no overlap)." if self.locale.lang=='en' else f"Оценка только по русским записям INPX: {cat[0]['name']} · записей {n:,}. Исключается {x:,} / {y/GB:.3f} ГБ; остаётся {n-x:,} / {(b-y)/GB:.3f} ГБ (без пересечений).")
        def sorting(k):sort[0]=k;render()
        for k,t,width in [('flag','Искл.',55),('name','Жанр',270),('code','Код',190),('count','Книг',95),('size','ГБ',90)]:tree.heading(k,text=T(t),command=lambda k=k:sorting(k));tree.column(k,width=width,stretch=k in ('name','code'))
        def change(keys,on=None):
            for k in keys:
                # aliases of default exclusions move together
                aliases={a for a in EXCLUDED if label(a)==label(k)} or {k};active=(k not in selected) if on is None else on
                if active:selected.update(aliases)
                else:selected.difference_update(aliases)
            render()
        def flag_click(e):
            if tree.identify_region(e.x,e.y)=='cell' and tree.identify_column(e.x)=='#1' and tree.identify_row(e.y):change([tree.identify_row(e.y)]);return 'break'
        def double_click(e):
            if tree.identify_region(e.x,e.y)=='cell' and tree.identify_column(e.x)!='#1' and tree.identify_row(e.y):change([tree.identify_row(e.y)]);return 'break'
        tree.bind('<Button-1>',flag_click);tree.bind('<Double-1>',double_click);search.trace_add('write',render);show.trace_add('write',render);group.trace_add('write',render)
        buttons=ttk.Frame(f);buttons.grid(row=4,column=0,sticky='ew',pady=5)
        for t,fn in [('Исключить выбранные',lambda:change(tree.selection(),True)),('Вернуть выбранные',lambda:change(tree.selection(),False)),('Исключить показанные',lambda:change(tree.get_children(),True)),('Вернуть показанные',lambda:change(tree.get_children(),False))]:ttk.Button(buttons,text=T(t),command=fn).pack(side='left',padx=2)
        pbar=ttk.Frame(f);pbar.grid(row=5,column=0,sticky='ew');
        def preset(v):selected.clear();selected.update(v);render()
        def old_preset():ru.set(True);preset(EXCLUDED)
        def reset_all():ru.set(False);preset([])
        ttk.Button(pbar,text=T('Прежний набор'),command=old_preset).pack(side='left');ttk.Button(pbar,text=T('Сбросить всё'),command=reset_all).pack(side='left');
        def save_profile():
            if not self.locked and profile.get().strip():self.profiles[profile.get().strip()]={'genres':sorted(selected),'russian_only':ru.get()};self.save();combo.configure(values=list(self.profiles))
        def load_profile():
            v=self.profiles.get(profile.get())
            if v is None:return
            if isinstance(v,dict):ru.set(bool(v.get('russian_only',False)));preset(v.get('genres',[]))
            else:ru.set(True);preset(v)
        combo=ttk.Combobox(pbar,values=list(self.profiles),textvariable=profile,width=25);combo.pack(side='left',padx=3);ttk.Button(pbar,text=T('Загрузить'),command=load_profile).pack(side='left');ttk.Button(pbar,text=T('Сохранить профиль'),command=lambda:self.confirm('Профиль','Сохранить набор фильтров?',save_profile)).pack(side='left')
        def load_index():
            path=self.idx.get().strip() or filedialog.askopenfilename(filetypes=[('INPX','*.inpx')]);
            if not path:return
            msg.set(T('Чтение INPX…'));q=queue.Queue()
            def job():
                try:q.put((True,read_catalog(path)))
                except Exception as e:q.put((False,str(e)))
            threading.Thread(target=job,daemon=True).start()
            def wait():
                if not w.winfo_exists():return
                try:ok,data=q.get_nowait()
                except queue.Empty:after_owned(w,200,wait);return
                if ok:cat[0]=data;self.cat=data;rebuild_counts();render()
                else:msg.set(data)
            after_owned(w,200,wait)
        bottom=ttk.Frame(f);bottom.grid(row=6,column=0,sticky='ew',pady=5);ttk.Button(bottom,text=T('Загрузить текущий INPX'),command=load_index).pack(side='left');ttk.Checkbutton(bottom,text=T('Только русский + неопределённый'),variable=ru).pack(side='left',padx=8)
        def apply():
            if self.locked:return
            self.excluded=set(selected);self.russian_only.set(ru.get());self.update_filter_label();self.save();w.destroy();self.logline(T('Фильтры сохранены для следующего запуска.'))
        ttk.Button(bottom,text=T('Отмена'),command=w.destroy).pack(side='right');ttk.Button(bottom,text=T('Применить'),command=lambda:self.confirm('Фильтры','Сохранить изменения для следующего запуска?',apply)).pack(side='right',padx=4);render()
    def options(self):
        if self.locked or self.running:return
        w=tk.Toplevel(self.root);w.title(tr('Настройки v4.1 RC3',self.locale.lang));w.transient(self.root);f=ttk.Frame(w,padding=15);f.pack(fill='both',expand=True);f.columnconfigure(1,weight=1)
        workers=tk.IntVar(value=self.workers.get());theme=tk.StringVar(value=self.theme.get());awake=tk.BooleanVar(value=self.keepawake.get());state=tk.StringVar(value=self.state.get());buffer=tk.IntVar(value=self.buffer_mib.get());perf=tk.StringVar(value=self.performance_profile.get());cluster=tk.StringVar(value=str(self.analysis_cluster.get()//1024));profiles={'Автоматический':'auto','Оригинальный':'original','Высокое качество (уровни 0–2)':'high','Компактный':'compact','Пользовательский предел (0–5)':'custom'};quality=tk.StringVar(value=next((k for k,v in profiles.items() if v==self.quality_profile.get()),'Автоматический'));maxlevel=tk.IntVar(value=self.max_level.get());langs=tk.BooleanVar(value=self.review_languages.get());retry=tk.BooleanVar(value=self.retry_errors.get())
        def display_combo(canonical, choices, **kwargs):
            choices=list(choices);shown=tk.StringVar(master=w,value=tr(canonical.get(),self.locale.lang));widget=ttk.Combobox(f,textvariable=shown,values=[tr(x,self.locale.lang) for x in choices],state='readonly',**kwargs)
            widget.bind('<<ComboboxSelected>>',lambda e:canonical.set(choices[widget.current()]) if widget.current()>=0 else None)
            return widget
        def item(row,title,widget):ttk.Label(f,text=title).grid(row=row,column=0,sticky='w',pady=4,padx=(0,8));widget.grid(row=row,column=1,sticky='ew',pady=4)
        item(0,tr('Рабочих процессов (1–61, ручной)',self.locale.lang),ttk.Spinbox(f,from_=1,to=61,textvariable=workers,width=6));item(1,tr('Буфер (32–32768 МиБ, ручной)',self.locale.lang),ttk.Spinbox(f,from_=32,to=32768,increment=32,textvariable=buffer,width=6));item(2,tr('Кластер модельного плана (КиБ)',self.locale.lang),ttk.Combobox(f,textvariable=cluster,values=['4','8','16','32','64','128'],state='readonly'));item(3,tr('Профиль изображений',self.locale.lang),display_combo(quality,profiles,width=36));item(4,tr('Предел уровня (пользовательский)',self.locale.lang),ttk.Spinbox(f,from_=0,to=5,textvariable=maxlevel,width=6));item(5,tr('Тема',self.locale.lang),display_combo(theme,['Системная','Светлая','Тёмная']));ttk.Checkbutton(f,text=tr('Повторно проверить сомнительные языки из прежней базы',self.locale.lang),variable=langs).grid(row=6,column=0,columnspan=2,sticky='w',pady=4);ttk.Checkbutton(f,text=tr('Повторить все оставшиеся ошибки при следующем запуске',self.locale.lang),variable=retry).grid(row=7,column=0,columnspan=2,sticky='w',pady=4);ttk.Checkbutton(f,text=tr('Не давать Windows перейти в сон во время работы',self.locale.lang),variable=awake).grid(row=8,column=0,columnspan=2,sticky='w',pady=4)
        ttk.Label(f,text=tr('Рабочая папка (пусто — отдельный проект v4.0 на ПК)',self.locale.lang)).grid(row=9,column=0,columnspan=2,sticky='w',pady=(8,2));ttk.Entry(f,textvariable=state,width=65).grid(row=10,column=0,columnspan=2,sticky='ew');ttk.Button(f,text=tr('Обзор…',self.locale.lang),command=lambda:self.pick(state,'dir')).grid(row=11,column=0,sticky='w');ttk.Button(f,text=tr('Межавторские серии',self.locale.lang),command=lambda:self.open_path(SERIES_FILE)).grid(row=11,column=1,sticky='e',pady=5)
        reserve=tk.IntVar(value=self.reserve_gb.get());item(12,tr('Технический резерв (ГБ)',self.locale.lang),ttk.Spinbox(f,from_=0,to=100,textvariable=reserve,width=6));limit=tk.IntVar(value=self.limit_gb.get());item(13,tr('Лимит (ГБ; 0 = автоматически)',self.locale.lang),ttk.Spinbox(f,from_=0,to=100000,textvariable=limit,width=10));ttk.Label(f,text=tr('Авто: ёмкость выбранного тома (без тома модель 1000 ГБ). Запись ограничена реальным свободным местом и резервом. Уже записанные книги не удаляются.',self.locale.lang),wraplength=650).grid(row=14,column=0,columnspan=2,sticky='w',pady=6)
        fmt=tk.StringVar(value=self.output_format.get());zl=tk.StringVar(value=str(self.zip_level.get()))
        item(15,tr('Формат библиотеки',self.locale.lang),ttk.Combobox(f,textvariable=fmt,values=['fb2','fb2.zip'],state='readonly'));item(16,tr('Уровень ZIP',self.locale.lang),ttk.Combobox(f,textvariable=zl,values=['1','6','9'],state='readonly'))
        ttk.Label(f,text=tr('FB2 и FB2.ZIP — основные форматы. ZIP: полная распаковка и новое сжатие, точный расчёт; без уменьшения изображений. Формат и уровень существующего проекта фиксированы.',self.locale.lang),wraplength=650).grid(row=17,column=0,columnspan=2,sticky='w')
        item(18,tr('Профиль производительности',self.locale.lang),display_combo(perf,NAMES))
        desc=tk.StringVar()
        def describe(*_):
            try:
                b=budget(perf.get(),workers.get(),buffer.get());desc.set(f'{PROFILES.get(b.profile,(0,0,"Ручной выбор"))[2]}. Сейчас: {b.workers} процессов, {b.mib} МиБ. Ограничивается доступной RAM и CPU.')
            except (ValueError,tk.TclError):desc.set(tr('Введите корректные параметры.',self.locale.lang))
        for var in (perf,workers,buffer):var.trace_add('write',describe)
        describe();ttk.Label(f,textvariable=desc,wraplength=650).grid(row=19,column=0,columnspan=2,sticky='w')
        batch=tk.StringVar(value=str(self.write_batch.get()))
        item(20,tr('Фиксация SQLite (книг за пакет)',self.locale.lang),ttk.Combobox(f,textvariable=batch,values=['1','16','64'],state='readonly'))
        ttk.Label(f,text=tr('1 — проверенный пофайловый режим. 16/64 — экспериментальная пакетная фиксация; проверка каждого файла сохраняется. Не открывайте незавершённый пакет в старых версиях.',self.locale.lang),wraplength=650).grid(row=21,column=0,columnspan=2,sticky='w')
        def apply():
            if self.locked or self.running:return
            self.write_batch.set(int(batch.get()))
            self.performance_profile.set(perf.get())
            self.output_format.set(fmt.get());self.zip_level.set(int(zl.get()))
            self.limit_gb.set(max(0,min(100000,limit.get())));self.reserve_gb.set(max(0,min(100,reserve.get())));self.set('reserve',f'{self.limit_gb.get() or "Авто"} / {self.reserve_gb.get()} ГБ');self.workers.set(max(1,min(61,workers.get())));self.buffer_mib.set(max(32,min(32768,buffer.get())));self.analysis_cluster.set(int(cluster.get())*1024);self.quality_profile.set(profiles[quality.get()]);self.max_level.set(max(0,min(5,maxlevel.get())));self.review_languages.set(langs.get());self.retry_errors.set(retry.get());self.theme.set(theme.get());self.keepawake.set(awake.get());self.state.set(state.get());self.current_state=None;self.apply_theme();self.save();w.destroy()
        ttk.Button(f,text=tr('Сохранить',self.locale.lang),command=lambda:self.confirm(tr('Настройки',self.locale.lang),tr('Сохранить параметры?',self.locale.lang),apply)).grid(row=22,column=1,sticky='e',pady=6)
if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    root=tk.Tk();App(root);root.mainloop()
