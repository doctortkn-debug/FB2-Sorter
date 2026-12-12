"""Read-only inventory and integrity check, independent of source archives."""
import csv, json, os, stat, shutil, sqlite3, contextlib, time, unicodedata, zipfile, io
from pathlib import Path
from migration import ro, legacy_lock


def path_key(p):
    return unicodedata.normalize('NFC',str(p).replace('\\','/')).casefold()


def is_link(p):
    s=p.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s,'st_file_attributes',0)&0x400)


def checked_path(root, rel):
    from engine import safe_relative
    root=Path(root).resolve(); p=root
    for part in safe_relative(rel).parts:
        p=p/part
        if is_link(p):raise ValueError('Ссылка / точка повторного анализа: не открывается')
    if not p.resolve().is_relative_to(root):raise ValueError('Путь вне библиотеки')
    return p


def audit(root, db, state, tick=lambda:None, progress=lambda *a:None, limit=None, reserve=0):
    from engine import parse, validate_binaries, sha, cluster_size, alloc, dir_overhead, u16, fit, volume_identity, Stop
    root=Path(root).resolve(); state=Path(state).resolve()
    if not root.is_dir():raise ValueError('Папка библиотеки недоступна')
    if state==root or root in state.parents:raise ValueError('Отчёты должны находиться вне библиотеки')
    cfg=dict(db.execute('SELECT k,v FROM config'))
    if not cfg.get('destination') or Path(cfg['destination']).resolve()!=root:raise ValueError('Папка не соответствует назначению рабочей базы')
    identity=volume_identity(root)
    if cfg.get('destination_volume') and cfg['destination_volume']!=identity:raise ValueError('Подключён другой том')
    c=cluster_size(root); rows=db.execute('SELECT uid,path,size,digest,level FROM exports ORDER BY path').fetchall(); plan=db.execute('SELECT uid,path,level,size FROM plan').fetchall()
    if not rows and not plan:raise ValueError('В базе нет плана или записанных книг')
    expected={path_key(r[1]):r for r in rows}; planned={path_key(r[1]):r for r in plan}; issues=[]; good=0; allocated=0; observed=0; extra=0; missing=0; damaged=0; pending=0; last=0
    def check():
        nonlocal last
        tick(); now=time.monotonic()
        if now-last>=1:
            if not root.is_dir() or volume_identity(root)!=identity:raise ValueError('Том библиотеки отключён или изменился')
            last=now
    def issue(p,s):issues.append((str(p),str(s)))
    progress('Проверка файлов',0,len(rows),'Размер, SHA-256, структура FB2 и изображения')
    for n,r in enumerate(rows,1):
        check(); rel=r[1]
        try:
            p=checked_path(root,rel)
            if not p.is_file():raise FileNotFoundError(rel)
            if p.stat().st_size!=r[2]:raise ValueError('Размер файла не совпадает')
            if u16(str(p))>240 or u16(rel)>200 or any(not fit(x,255) for x in Path(rel).parts):raise ValueError('Слишком длинный путь')
            raw=p.read_bytes()
            if sha(raw)!=r[3]:raise ValueError('Контрольная сумма SHA-256 не совпадает')
            if p.name.lower().endswith('.fb2.zip'):
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    items=[i for i in z.infolist() if not i.is_dir()]
                    if len(items)!=1 or not items[0].filename.lower().endswith('.fb2'):raise ValueError('Ожидался один FB2 в ZIP')
                    raw=z.read(items[0])
            validate_binaries(parse(raw)); good+=1; allocated+=alloc(r[2],c)
        except FileNotFoundError:missing+=1;issue(rel,'Отсутствует')
        except Stop:raise
        except Exception as e:damaged+=1;issue(rel,str(e))
        if n%100==0 or n==len(rows):progress('Проверка файлов',n,len(rows),rel)
    exported_uid={r[0]:(r[1],r[4],r[2]) for r in rows}
    for uid,p,level,size in plan:
        check()
        if exported_uid.get(uid)!=(p,level,size):pending+=1;issue(p,'Запланированный файл ещё не записан в требуемой версии')
    progress('Проверка каталогов',0,0,'Поиск лишних FB2 и недоступных папок')
    def walk_error(e):issue(getattr(e,'filename',root),'Ошибка обхода: '+str(e))
    for folder,dirs,files in os.walk(root,followlinks=False,onerror=walk_error):
        check(); folder=Path(folder)
        if folder==root and root==Path(root.anchor):
            dirs[:]=[d for d in dirs if d.casefold() not in ('system volume information','$recycle.bin')]
        for d in dirs[:]:
            try:
                if is_link(folder/d):dirs.remove(d);issue((folder/d).relative_to(root),'Ссылка на каталог: пропущена')
            except OSError as e:dirs.remove(d);issue((folder/d).relative_to(root),e)
        for name in files:
            check(); p=folder/name
            if not p.name.casefold().endswith(('.fb2','.fb2.zip')):continue
            observed+=1; rel=str(p.relative_to(root)); k=path_key(rel)
            if k not in expected:
                extra+=1;issue(rel,'FB2 не зарегистрирован в экспорте' + (' (есть в плане)' if k in planned else ''))
            else:
                try:
                    if is_link(p):issue(rel,'Ссылка вместо обычного файла')
                except OSError as e:issue(rel,'Ошибка доступа при обходе: '+str(e))
            if observed%1000==0:progress('Проверка каталогов',observed,0,rel)
    check(); directories=dir_overhead([r[1] for r in rows],c); free=shutil.disk_usage(root).free
    if limit is not None and allocated+directories>limit:issue('Библиотека','Превышение расчётного лимита')
    if free<reserve:issue('Накопитель','Свободное пространство ниже резерва')
    result=dict(verified=len(rows),ok=good,issues=len(issues),missing=missing,damaged=damaged,pending=pending,unregistered=extra,actual_fb2=observed,planned=len(plan),allocated_files=allocated,estimated_directories=directories,free=free,complete=True,root=str(root),checked_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    state.mkdir(parents=True,exist_ok=True)
    for name in ('verification.csv','verification.json'):
        p=state/name; tmp=p.with_suffix(p.suffix+'.partial')
        if name.endswith('.csv'):
            with tmp.open('w',encoding='utf-8-sig',newline='') as f:w=csv.writer(f,delimiter=';');w.writerow(['Путь','Проблема']);w.writerows(issues)
        else:tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(tmp,p)
    progress('Проверка завершена',len(rows),len(rows),f'Исправных: {good:,}; замечаний: {len(issues):,}');return result


def audit_project(root,state,tick,progress,reserve=0):
    state=Path(state)
    with legacy_lock(state),contextlib.closing(ro(state/'state.sqlite3')) as db:
        return audit(root,db,state,tick,progress,reserve=reserve)
