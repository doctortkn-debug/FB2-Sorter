"""Conservative one-way copy from an observed inventory; never overwrite books."""
import contextlib, hashlib, json, os, shutil, sqlite3, tempfile, stat
from pathlib import Path
from engine import volume_identity, safe_relative, cluster_size, alloc
from library_audit import is_link, checked_path
from catalog41 import supported
from migration import ro


def hash_file(p,tick):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while True:
            tick(); b=f.read(1024*1024)
            if not b:break
            h.update(b)
    return h.hexdigest()


def publish(tmp,dst):
    # Windows rename refuses existing destinations, including on exFAT.
    # POSIX hard-link publishes atomically without replacing an existing name.
    if os.name=='nt': os.rename(tmp,dst)
    else: os.link(tmp,dst); tmp.unlink()


def target_path(root,rel,create=False):
    if '\\' in rel or ':' in rel:raise ValueError('Недопустимый путь: '+rel)
    parts=safe_relative(rel).parts
    p=root
    for part in parts[:-1]:
        p=p/part
        if not p.exists() and not p.is_symlink():
            if not create: return root.joinpath(*parts)
            p.mkdir()
        if is_link(p) or not p.is_dir():raise ValueError('Небезопасная папка: '+str(p))
    return p/parts[-1]


def synchronize(source,destination,manifest,report,*,execute=False,reserve=0,tick=lambda:None):
    """Dry run by default. Rechecks source hashes and never replaces destination files.
    Completed files survive cancellation; report records partial progress.
    Requires exclusive user access to both trees during operation.
    """
    source,destination,manifest,report=map(Path,(source,destination,manifest,report))
    if any(is_link(p) or not p.is_dir() for p in (source,destination)):raise ValueError('Нужны две обычные папки')
    source,destination=source.resolve(),destination.resolve()
    if source==destination or source in destination.parents or destination in source.parents:raise ValueError('Библиотеки должны быть раздельными')
    report=report.absolute(); manifest=manifest.resolve()
    if any(root==report.resolve() or root in report.resolve().parents for root in (source,destination)):raise ValueError('Отчёт вне библиотек')
    ids=[volume_identity(p) for p in (source,destination)]
    def check():
        tick()
        if any(not p.is_dir() or is_link(p) or volume_identity(p)!=v for p,v in zip((source,destination),ids)):raise ValueError('Том изменился или отключён')
    counts=dict(missing=0,same=0,conflict=0,copied=0,bytes=0,allocated=0)
    c=cluster_size(destination)
    with contextlib.closing(ro(manifest)) as db:
        info=dict(db.execute('SELECT k,v FROM info'))
        if info.get('kind')!='observed_inventory_not_verified' or Path(info['root']).resolve()!=source:raise ValueError('Реестр относится к другой библиотеке')
        if db.execute('SELECT key FROM files GROUP BY key HAVING count(*)>1 LIMIT 1').fetchone():raise ValueError('Неоднозначные имена в реестре')
        with report.open('x',encoding='utf-8') as log:
            def record(**data):log.write(json.dumps(data,ensure_ascii=False)+'\n');log.flush()
            record(status='started',execute=execute,source=str(source),destination=str(destination))
            try:
                for rel,size,digest in db.execute('SELECT path,size,digest FROM files ORDER BY path'):
                    check()
                    if not supported(rel) or size<0 or len(digest)!=64:raise ValueError('Некорректная запись реестра')
                    src=checked_path(source,rel); dst=target_path(destination,rel)
                    if not src.is_file() or src.stat().st_size!=size or hash_file(src,check)!=digest:raise ValueError('Источник изменён: '+rel)
                    if dst.exists() or dst.is_symlink():
                        same=not is_link(dst) and dst.is_file() and dst.stat().st_size==size and hash_file(dst,check)==digest
                        status='same' if same else 'conflict';counts[status]+=1
                        if not same:record(status=status,path=rel)
                        continue
                    counts['missing']+=1;counts['bytes']+=size;counts['allocated']+=alloc(size,c)
                    if not execute:record(status='missing',path=rel,size=size);continue
                    if shutil.disk_usage(destination).free<alloc(size,c)+reserve:raise OSError('Недостаточно места с учётом резерва')
                    dst=target_path(destination,rel,True)
                    fd,tmp=tempfile.mkstemp(prefix='.fb2sync-',suffix='.partial',dir=dst.parent);tmp=Path(tmp)
                    try:
                        with os.fdopen(fd,'wb') as out,src.open('rb') as inp:
                            while True:
                                check(); data=inp.read(1024*1024)
                                if not data:break
                                out.write(data)
                            out.flush();os.fsync(out.fileno())
                        if tmp.stat().st_size!=size or hash_file(tmp,check)!=digest:raise ValueError('Копия не совпадает: '+rel)
                        check();publish(tmp,dst);counts['copied']+=1;record(status='copied',path=rel,sha256=digest)
                    finally:
                        with contextlib.suppress(FileNotFoundError):tmp.unlink()
                record(status='complete',**counts)
            except BaseException:
                record(status='interrupted',**counts);raise
    return counts
