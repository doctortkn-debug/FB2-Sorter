"""Safe project import/export. SQLite backup API, never overwrite an existing project."""
from pathlib import Path,PurePosixPath
import contextlib,sqlite3,os,json,tempfile,zipfile,shutil,subprocess,time

REQUIRED={'config','idx','sources','books','exports','plan'}
VERSIONS={'3.0.0','3.1.0','3.2.0','3.3.0','3.4.0','3.5.0','4.0.0','4.1.0'}
COMPACT=('run_summary.json',)
SHORT=COMPACT+('summary.json','plan.json','errors.csv','archives.csv','duplicates.csv','normalization.csv','author_evidence.csv','editorial_series.csv','repairs.csv','review_warnings.csv','performance.csv','disk_performance.csv','verification.csv','verification.json','Итог.txt','Итог.html','last_error.txt','import_origin.json','settings_snapshot.json','error_candidates.csv','bibliographic_applied.csv','Исчезнувшие и изменённые книги.txt','Каталог библиотеки.txt','SHA256SUMS.txt','Summary EN.txt','Summary EN.html','Historical books EN.txt','Library catalog.txt')
FULL=SHORT+('books.csv',)

def ro(path):return sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=10)

def inspect_database(path,quick=True):
    with contextlib.closing(ro(path)) as db:
        names={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED<=names:raise ValueError('Это не полная рабочая база FB2 Sorter')
        cfg=dict(db.execute('SELECT k,v FROM config'))
        if cfg.get('version') not in VERSIONS:raise ValueError('Неизвестная версия рабочей базы: '+str(cfg.get('version')))
        if quick:
            errors=db.execute('PRAGMA quick_check').fetchall()
            if errors!=[('ok',)]:raise ValueError('SQLite: '+str(errors[:5]))
        return {'version':cfg['version'],'source':cfg.get('source'),'destination':cfg.get('destination'),'index':cfg.get('index'),'counts':dict(db.execute('SELECT status,COUNT(*) FROM books GROUP BY status')),'exports':db.execute('SELECT COUNT(*) FROM exports').fetchone()[0]}

@contextlib.contextmanager
def legacy_lock(folder):
    p=Path(folder)/'project.lock'
    if not p.exists():yield;return
    with p.open('r+b') as f:
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise ValueError('Закройте старую версию FB2 Sorter перед импортом.') from e
        try:yield
        finally:
            if os.name=='nt':
                f.seek(0)
                with contextlib.suppress(OSError):msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def publish_new(tmp,dst):
    """Publish a completed file without replacing another writer's destination."""
    if os.name=='nt':os.rename(tmp,dst)
    else:os.link(tmp,dst);tmp.unlink()

def backup_database(src,dst,progress=None):
    """Consistent snapshot including committed WAL; use a new temporary file and publish atomically."""
    src,dst=Path(src),Path(dst);dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():raise FileExistsError(str(dst))
    tmp=dst.with_name(dst.name+'.partial')
    if tmp.exists():raise FileExistsError('Осталась временная копия: '+str(tmp))
    try:
        with contextlib.closing(ro(src)) as old,contextlib.closing(sqlite3.connect(tmp)) as new:
            old.backup(new,pages=4096,progress=progress,sleep=.05)
            # A self-contained snapshot, no dependency on WAL/SHM sidecars.
            new.execute('PRAGMA journal_mode=DELETE');new.commit()
        with tmp.open('r+b') as f:os.fsync(f.fileno())
        if dst.exists():raise FileExistsError(str(dst))
        publish_new(tmp,dst)
    finally:
        with contextlib.suppress(FileNotFoundError):tmp.unlink()

def sevenzip():
    for n in ('7z','7zz','7za'):
        if shutil.which(n):return shutil.which(n)
    for k in ('ProgramFiles','ProgramFiles(x86)'):
        if os.environ.get(k):
            p=Path(os.environ[k])/'7-Zip'/'7z.exe'
            if p.is_file():return str(p)
    return None

def safe_member(n):
    p=PurePosixPath(n.replace('\\','/'))
    return not p.is_absolute() and '..' not in p.parts and ':' not in n and '*' not in n and '?' not in n and not n.startswith(('-', '@'))

class Archive:
    def __init__(self,p):
        self.p=Path(p).resolve();self.z=None;self.exe=None;self.tar=None
        if self.p.suffix.lower()=='.zip':
            self.z=zipfile.ZipFile(self.p);self.names=[x.filename for x in self.z.infolist() if not x.is_dir()]
        elif self.p.suffix.lower()=='.7z':
            self.exe=sevenzip()
            if self.exe:
                r=subprocess.run([self.exe,'l','-slt','-ba','-sccUTF-8',str(self.p)],capture_output=True,check=True)
                self.names=[s[7:] for s in r.stdout.decode('utf-8','strict').splitlines() if s.startswith('Path = ')]
            else:
                self.tar=shutil.which('bsdtar') or shutil.which('tar')
                if not self.tar:raise ValueError('Для импорта 7z распакуйте архив вручную или установите 7-Zip.')
                r=subprocess.run([self.tar,'-tf',str(self.p)],capture_output=True)
                if r.returncode:raise ValueError('Этот tar не читает 7z. Распакуйте архив вручную или установите 7-Zip.')
                self.names=r.stdout.decode('utf-8','strict').splitlines()
        else:raise ValueError('Поддерживаются ZIP и 7z')
    def __enter__(self):return self
    def __exit__(self,*_):
        if self.z:self.z.close()
    def find(self,base):
        names=[n for n in self.names if safe_member(n) and PurePosixPath(n.replace('\\','/')).name.casefold()==base.casefold()]
        if len(names)>1:raise ValueError('В архиве несколько файлов '+base)
        return names[0] if names else None
    def extract(self,n,dst):
        if not safe_member(n) or n not in self.names:raise ValueError('Недопустимое имя в архиве')
        with open(dst,'wb') as f:
            if self.z:
                with self.z.open(n) as inp:shutil.copyfileobj(inp,f,1024*1024)
            else:
                args=[self.exe,'x','-so','-y','-sccUTF-8',str(self.p),n] if self.exe else [self.tar,'-xOf',str(self.p),n]
                r=subprocess.run(args,stdout=f,stderr=subprocess.PIPE)
                if r.returncode:raise ValueError('Ошибка распаковки '+n)

def import_project(source,dest,progress=None):
    """Import a directory, database or backup archive. The original is left untouched."""
    source,dest=Path(source).resolve(),Path(dest).resolve();target=dest/'state.sqlite3'
    if target.exists():raise FileExistsError('В выбранной папке уже есть проект. Выберите новую рабочую папку.')
    dest.mkdir(parents=True,exist_ok=True)
    # No other active/partial project may be merged into this destination.
    if (dest/'intent.json').exists():raise ValueError('В целевой рабочей папке есть незавершённая операция записи.')
    with tempfile.TemporaryDirectory(prefix='fb2-import-',dir=dest) as td:
        tmp=Path(td);intent=None
        if source.is_dir():db=source/'state.sqlite3';intent=source/'intent.json';lock=legacy_lock(source)
        elif source.suffix.lower() in ('.zip','.7z'):
            with Archive(source) as a:
                n=a.find('state.sqlite3')
                if not n:raise ValueError('Архив содержит только диагностику, без state.sqlite3. Полное продолжение анализа невозможно.')
                db=tmp/'state.sqlite3';a.extract(n,db)
                # A naked WAL cannot be silently ignored.
                for suffix in ('-wal','-shm'):
                    name=a.find('state.sqlite3'+suffix)
                    if name:a.extract(name,tmp/('state.sqlite3'+suffix))
                name=a.find('intent.json')
                if name:intent=tmp/'intent.json';a.extract(name,intent)
                name=a.find('author_aliases.json')
                if name:a.extract(name,tmp/'author_aliases.json')
            lock=contextlib.nullcontext()
        else:db=source;intent=source.parent/'intent.json';lock=legacy_lock(source.parent)
        if not db.is_file():raise ValueError('Не найден state.sqlite3')
        if db.resolve()==target.resolve():raise ValueError('Нельзя импортировать проект в самого себя')
        with lock:
            info=inspect_database(db,quick=True)
            staged=tmp/'snapshot.sqlite3';backup_database(db,staged,progress)
            verified=inspect_database(staged,quick=True)
            if info!=verified:raise ValueError('Снимок базы не совпал с исходной базой; импорт отменён.')
            if intent and intent.is_file():shutil.copyfile(intent,tmp/'intent_copy.json')
            if target.exists():raise FileExistsError(str(target))
            publish_new(staged,target)
            if (tmp/'intent_copy.json').exists():os.replace(tmp/'intent_copy.json',dest/'intent.json')
            origin=dict(info,imported_from=str(source),imported_at=time.strftime('%Y-%m-%d %H:%M:%S'))
            (dest/'import_origin.json').write_text(json.dumps(origin,ensure_ascii=False,indent=2),encoding='utf-8')
            # Preserve optional manual alias rules only, not stale reports/plans on disk.
            aliases=(source/'author_aliases.json') if source.is_dir() else (tmp/'author_aliases.json') if source.suffix.lower() in ('.zip','.7z') else (source.parent/'author_aliases.json')
            if aliases.is_file():shutil.copyfile(aliases,dest/'author_aliases.json')
            return origin

def diagnostic_export(state,out,mode='short',progress=None):
    state,out=Path(state),Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    if out.exists():raise FileExistsError('Файл уже существует: '+str(out))
    if mode not in ('compact','short','full','backup'):raise ValueError('Неизвестный режим диагностики')
    files=COMPACT if mode=='compact' else SHORT if mode=='short' else FULL
    tmp=out.with_name(out.name+'.partial')
    if tmp.exists():raise FileExistsError(str(tmp))
    try:
        with legacy_lock(state),tempfile.TemporaryDirectory(prefix='fb2-backup-',dir=out.parent) as td:
            if mode=='compact' and not (state/'run_summary.json').is_file():raise ValueError('Нет компактного отчёта RC3; выполните анализ проекта')
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
                for n in files:
                    p=state/n
                    if p.is_file():z.write(p,n)
                if mode=='backup':
                    snapshot=Path(td)/'state.sqlite3';backup_database(state/'state.sqlite3',snapshot,progress);z.write(snapshot,'state.sqlite3')
                    for n in ('intent.json','author_aliases.json'):
                        if (state/n).is_file():z.write(state/n,n)
                z.writestr('diagnostic_manifest.json',json.dumps({'format':'FB2 Sorter diagnostics','mode':mode,'created':time.strftime('%Y-%m-%d %H:%M:%S')},ensure_ascii=False))
        if out.exists():raise FileExistsError(str(out))
        publish_new(tmp,out)
    finally:
        with contextlib.suppress(FileNotFoundError):tmp.unlink()
    return out

def read_diagnostic(source):
    source=Path(source);wanted=('run_summary.json','summary.json','plan.json','verification.json')
    result={}
    if source.is_dir():
        for n in wanted:
            p=source/n
            if p.is_file() and p.stat().st_size<20_000_000:result[n]=json.loads(p.read_text(encoding='utf-8-sig'))
    elif source.suffix.lower() in ('.zip','.7z'):
        with Archive(source) as a,tempfile.TemporaryDirectory() as td:
            for n in wanted:
                member=a.find(n)
                if member:
                    p=Path(td)/n;a.extract(member,p)
                    if p.stat().st_size<20_000_000:result[n]=json.loads(p.read_text(encoding='utf-8-sig'))
    elif source.name in wanted:result[source.name]=json.loads(source.read_text(encoding='utf-8-sig'))
    else:raise ValueError('Выберите папку, ZIP/7z или JSON отчёта')
    if not result:raise ValueError('Сводные отчёты не найдены')
    return result
