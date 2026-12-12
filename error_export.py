"""Read-only extraction of failed FB2 files into small diagnostic archives."""
from pathlib import Path, PureWindowsPath
import csv, contextlib, collections, hashlib, io, json, os, shutil, tempfile, time, zipfile
from migration import legacy_lock, ro
from normalization import author_key, title_key, idx_author, BUILTIN
from bibliographic import AUTHOR_ALIASES

ALIASES={author_key(a):author_key(b) for a,b in {**BUILTIN,**AUTHOR_ALIASES}.items()}

def akey(s):return ALIASES.get(author_key(s),author_key(s))
def identity(authors,title):
    a=tuple(sorted({akey(v) for v in authors if v}));t=title_key(title)
    return (a,t) if a and t else None

def lookup_idx(db,source,member):
    row=db.execute('SELECT data FROM idx WHERE archive=? AND member=?',(PureWindowsPath(source).name.casefold(),PureWindowsPath(member).stem.casefold())).fetchone()
    return json.loads(row[0]) if row else {}

def error_candidates(db,out,verification=None):
    failures=[];wanted=set()
    for uid,source,member,reason,size,meta in db.execute("SELECT uid,source,member,reason,size,meta FROM books WHERE status IN ('error','retry') ORDER BY source,ordinal"):
        ix=lookup_idx(db,source,member);m=json.loads(meta or '{}');authors=m.get('authors') or idx_author(ix.get('authors',''));title=m.get('title') or ix.get('title','');key=identity(authors,title)
        if key:wanted.add(key)
        failures.append((uid,source,member,reason,size,authors,title,key,{**ix,**{k:v for k,v in m.items() if v}}))
    hits=collections.Counter();registered=collections.Counter();details=collections.defaultdict(list)
    if wanted:
        wanted_titles={t for _,t in wanted}
        for meta,path,exported in db.execute("SELECT b.meta,p.path,e.uid IS NOT NULL AND e.path=p.path AND e.level=p.level AND e.size=p.size FROM plan p JOIN books b ON p.uid=b.uid LEFT JOIN exports e ON e.uid=p.uid WHERE b.status='keep'"):
            m=json.loads(meta);t=title_key(m.get('title',''))
            if t not in wanted_titles:continue
            key=identity(m.get('authors',[]),t)
            if key not in wanted:continue
            hits[key]+=1;registered[key]+=int(exported)
            if len(details[key])<8:details[key].append((m,path,bool(exported)))
            elif exported:
                for i,(_,_,is_registered) in enumerate(details[key]):
                    if not is_registered:details[key][i]=(m,path,True);break
    # Only a completed audit from this very operation can establish that a
    # registered candidate was actually checked on disk. A stale report cannot.
    checked=None
    if verification and verification.get('complete'):
        from library_audit import path_key
        issue_file=Path(out).parent/'verification.csv'
        if issue_file.is_file():
            sample_paths={path_key(p) for entries in details.values() for _,p,e in entries if e}
            bad=set()
            with issue_file.open(encoding='utf-8-sig',newline='') as f:
                for row in csv.reader(f,delimiter=';'):
                    if row and path_key(row[0]) in sample_paths:bad.add(path_key(row[0]))
            checked=sample_paths-bad
    stats=collections.Counter()
    with Path(out).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter=';');w.writerow(['UID','Архив','FB2','Ошибка','Размер','Автор (FB2/INPX)','Название (FB2/INPX)','Совпадающих автор+название в плане','Кандидаты (до 8)','Вывод','Зарегистрировано в экспорте (не проверка диска)','Сопоставление метаданных (до 8)'])
        for uid,s,m,r,z,a,t,key,original in failures:
            count=hits[key];status='Есть возможные альтернативы; перевод/редакция не подтверждены' if count else 'Нет точного совпадения автор+название' if key else 'Нет достаточных метаданных'
            stats['candidate' if count else 'no_match' if key else 'unknown']+=1
            comparisons=[]
            for candidate,path,exported in details[key]:
                evidence={}
                for field in ('lang','translators','series','num','publisher','year'):
                    left,right=original.get(field),candidate.get(field)
                    evidence[field]='unknown' if not left or not right else 'match' if left==right else 'different'
                verified=None if checked is None or not exported else path_key(path) in checked
                comparisons.append(dict(path=path,registered=exported,verified_this_run=verified,evidence=evidence,
                    original={k:original.get(k) for k in evidence},candidate={k:candidate.get(k) for k in evidence}))
            if registered[key]:stats['with_registered_candidate']+=1
            if any(c['verified_this_run'] for c in comparisons):stats['with_verified_sample_candidate']+=1
            w.writerow([uid,s,m,r,z,' | '.join(a),t,count,' | '.join(p for _,p,_ in details[key]),status,registered[key],json.dumps(comparisons,ensure_ascii=False)])
    return dict(stats)

def export_errors(state,src,parent,stop=None,progress=None,limit_bytes=120_000_000):
    """A distinct export directory; original source and SQLite are never modified.
    ZIP parts are bounded by uncompressed size (single oversized FB2 is reported separately).
    Files retain original bytes. No automatic upload or transmission occurs.
    """
    state=Path(state).resolve();src=Path(src).resolve();parent=Path(parent).resolve()
    if parent==src or src in parent.parents:raise ValueError('Выберите папку вне исходных архивов')
    if not src.is_dir() or not (state/'state.sqlite3').is_file():raise ValueError('Нет рабочей базы или источника')
    parent.mkdir(parents=True,exist_ok=True)
    target=parent/('FB2_errors_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(time.time_ns())[-8:])
    tmp=Path(tempfile.mkdtemp(prefix='fb2-errors-',dir=parent));part=0;used=0;z=None;archive=None;current=None;info=None;extracted=0;failed=0
    def cancelled():
        if stop is not None and stop.is_set():raise InterruptedError('Экспорт ошибок остановлен')
    def write_part():
        nonlocal z,part,used
        if z:z.close()
        part+=1;used=0;z=zipfile.ZipFile(tmp/f'errors_{part:03d}.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True)
    try:
        with legacy_lock(state),contextlib.closing(ro(state/'state.sqlite3')) as db:
            cfg=db.execute("SELECT v FROM config WHERE k='source'").fetchone()
            if not cfg or Path(cfg[0]).resolve()!=src:raise ValueError('Источник не соответствует рабочему проекту')
            rows=db.execute("SELECT uid,source,member,ordinal,stamp,rawsha,reason,size FROM books WHERE status IN ('error','retry') ORDER BY source,ordinal").fetchall()
            error_candidates(db,tmp/'error_candidates.csv')
            with (tmp/'manifest.csv').open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f,delimiter=';');w.writerow(['UID','Исходный архив','FB2','Причина ошибки','ZIP часть','Файл внутри','Байт','SHA256','Результат извлечения'])
                for n,(uid,source,member,ordinal,stamp,digest,reason,size) in enumerate(rows,1):
                    cancelled()
                    p=(src/source).resolve()
                    try:
                        if not p.is_relative_to(src) or p==src:raise ValueError('Небезопасный путь источника')
                        st=p.stat()
                        if f'{st.st_size}:{st.st_mtime_ns}'!=stamp:raise ValueError('Исходник изменён после анализа')
                        if p!=current:
                            if archive:archive.close()
                            archive=None;current=None
                            if p.suffix.casefold()=='.zip':archive=zipfile.ZipFile(p);info=archive.infolist()
                            current=p
                        if archive:
                            if ordinal<0 or ordinal>=len(info) or info[ordinal].filename!=member:raise ValueError('Имя/позиция FB2 не совпадает')
                            raw=archive.read(info[ordinal])
                        else:raw=p.read_bytes()
                        st=p.stat()
                        if f'{st.st_size}:{st.st_mtime_ns}'!=stamp:raise ValueError('Исходник изменён во время чтения')
                        sha=hashlib.sha256(raw).hexdigest()
                        if digest and digest!=sha:raise ValueError('Контрольная сумма исходника не совпадает')
                    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile) as e:
                        failed+=1;w.writerow([uid,source,member,reason,'','',size,'',str(e)])
                        if progress:progress(n,len(rows),f'Извлечено: {extracted}; недоступно: {failed}')
                        continue
                    # Conservative limit accounts for archive overhead; typical parts are far smaller.
                    if z is None or used+len(raw)+4096>limit_bytes:write_part()
                    name=hashlib.sha256(str(uid).encode()).hexdigest()+'.fb2'
                    z.writestr(name,raw);used+=len(raw)+4096;extracted+=1
                    w.writerow([uid,source,member,reason,f'errors_{part:03d}.zip',name,len(raw),sha,'OK' if len(raw)<limit_bytes else 'Одиночный большой FB2'])
                    if progress:progress(n,len(rows),f'Извлечено: {extracted}; недоступно: {failed}')
            if z:z.close();z=None
            if archive:archive.close();archive=None
        (tmp/'summary.json').write_text(json.dumps(dict(total=len(rows),extracted=extracted,failed=failed,parts=part),ensure_ascii=False,indent=2),encoding='utf-8')
        os.rename(tmp,target)
        return target
    finally:
        if z:z.close()
        if archive:archive.close()
        if tmp.exists():shutil.rmtree(tmp)
