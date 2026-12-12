"""Non-destructive selected-tree export; plan first, then verify before publishing."""
import os, hashlib, shutil, tempfile, stat
from pathlib import Path
from dataclasses import dataclass
from engine import volume_identity, cluster_size, alloc, parse, validate_binaries, zip_book
from library_audit import is_link, checked_path, path_key
from catalog41 import supported
from sync49 import hash_file, publish, target_path
from reader41 import read_payload
from export_formats417 import kind, rename, transform, FORMATS
from engine import Stop

@dataclass(frozen=True)
class Entry:
    source: str
    target: str
    source_hash: str
    digest: str
    size: int
    converted: bool
    status: str
    output: str = ""
    error: str = ""

@dataclass(frozen=True)
class Plan:
    source: Path
    destination: Path
    volumes: tuple
    entries: tuple
    level: int
    reserve: int
    allocated: int
    free: int


def roots(source,destination):
    a,b=map(Path,(source,destination))
    if any(not p.is_dir() or is_link(p) for p in (a,b)):raise ValueError('Select two ordinary folders / Выберите две обычные папки')
    a,b=a.resolve(),b.resolve()
    if a==b or a in b.parents or b in a.parents:raise ValueError('Source and destination must be separate / Папки должны быть раздельными')
    return a,b


def guard(a,b,volumes,tick):
    tick()
    if any(not p.is_dir() or is_link(p) or volume_identity(p)!=v for p,v in zip((a,b),volumes)):raise ValueError('Volume changed / Том изменился')


def files(root,selected):
    def walk(p):
        if is_link(p):raise ValueError('Link not supported / Ссылки не поддерживаются: '+str(p))
        if p.is_dir():
            with os.scandir(p) as it: children=sorted((Path(e.path) for e in it),key=lambda x:x.name.casefold())
            for child in children:
                if is_link(child):continue
                if child.is_dir() or (child.is_file() and supported(child)):yield from walk(child)
        elif p.is_file() and supported(p):yield p
        else:raise ValueError('Unsupported selection / Неподдерживаемый файл: '+str(p))
    seen=set()
    for rel in selected:
        p=root if rel in ("", ".") else checked_path(root,rel)
        for item in walk(p):
            k=item.relative_to(root).as_posix()
            if k not in seen:seen.add(k);yield k,item


def converted_bytes(p,level):
    raw=read_payload(p);validate_binaries(parse(raw));return zip_book(raw,level)


def existing(root,rel):
    from engine import safe_relative
    if "\\" in rel or ":" in rel:raise ValueError("Unsafe path")
    p=root/safe_relative(rel)
    # Detect case-insensitive collisions even on case-sensitive hosts.
    for part in Path(rel).parts:
        if not root.exists():return None
        if not root.is_dir():return False
        with os.scandir(root) as it:
            matches=[Path(e.path) for e in it if path_key(e.name)==path_key(part)]
        if not matches:return None
        if len(matches)!=1 or matches[0].name!=part:return False
        root=matches[0]
        if is_link(root):return False
    return p if p.is_file() else False


def plan_export(source,destination,selected,*,compress=False,level=6,reserve=0,tick=lambda:None,mapping=None,structure="full",fallback=False):
    if level not in (1,6,9) or reserve<0:raise ValueError('Invalid settings / Неверные настройки')
    a,b=roots(source,destination);volumes=tuple(volume_identity(p) for p in (a,b));check=lambda:guard(a,b,volumes,tick)
    entries=[];used=set();allocated=0;c=cluster_size(b)
    selected=tuple(selected)
    mapping=dict(mapping or {"FB2":"FB2.ZIP" if compress else "FB2"})
    if structure not in ("full","relative","flat") or any(k not in FORMATS or v not in (*FORMATS,"SKIP","REPACK") or (v=="REPACK" and k!="FB2.ZIP") for k,v in mapping.items()):raise ValueError("Invalid export options")
    for rel,p in files(a,selected):
        check();old=kind(p);out=mapping.get(old,old)
        if out=='SKIP':continue
        conv=out!=old
        base=rel
        if structure=='flat':base=p.name
        elif structure=='relative':
            candidates=[Path(x) for x in selected if x not in ('','.')] 
            parents=[x for x in candidates if Path(rel)==x or x in Path(rel).parents]
            if parents:base=Path(rel).relative_to(min(parents,key=lambda x:len(x.parts)).parent).as_posix()
        target=rename(base,old if out=='REPACK' else out)
        original=hash_file(p,check);error=''
        if conv:
            try:data=transform(p,out,level);digest=hashlib.sha256(data).hexdigest();size=len(data)
            except (Stop,MemoryError):raise
            except Exception as exc:
                error=str(exc)
                if not fallback:
                    entries.append(Entry(rel,target,original,'',0,True,'error',out,error));continue
                conv=False;out=old;target=base;digest=original;size=p.stat().st_size
        else:digest=original;size=p.stat().st_size
        check()
        k=path_key(target)
        if k in used:raise ValueError('Conflicting selected paths / Конфликт путей: '+target)
        used.add(k)
        dst=existing(b,target)
        status='missing' if dst is None else 'same' if dst is not False and dst.stat().st_size==size and hash_file(dst,check)==digest else 'conflict'
        if status=='missing':allocated+=alloc(size,c)
        entries.append(Entry(rel,target,original,digest,size,conv,status,out,error))
    return Plan(a,b,volumes,tuple(entries),level,reserve,allocated,shutil.disk_usage(b).free)


def execute_export(plan,*,tick=lambda:None):
    a,b=roots(plan.source,plan.destination);check=lambda:guard(a,b,plan.volumes,tick);check()
    if shutil.disk_usage(b).free<plan.allocated+plan.reserve:raise OSError('Insufficient space / Недостаточно места')
    counts={'copied':0,'same':0,'conflict':0,'error':0}
    for e in plan.entries:
        check()
        if e.status=="error":counts["error"]+=1;continue
        src=checked_path(a,e.source)
        if hash_file(src,check)!=e.source_hash:raise ValueError('Source changed / Источник изменился: '+e.source)
        dst=existing(b,e.target)
        if dst is not None:
            same=dst is not False and dst.stat().st_size==e.size and hash_file(dst,check)==e.digest
            counts['same' if same else 'conflict']+=1;continue
        if e.status!='missing':raise ValueError('Destination changed; plan again / Повторите планирование')
        if shutil.disk_usage(b).free<alloc(e.size,cluster_size(b))+plan.reserve:raise OSError('Insufficient space / Недостаточно места')
        dst=target_path(b,e.target,True)
        fd,name=tempfile.mkstemp(prefix='.fb2export-',suffix='.partial',dir=dst.parent);tmp=Path(name)
        try:
            with os.fdopen(fd,'wb') as out:
                if e.converted:out.write(transform(src,e.output,plan.level))
                else:
                    with src.open('rb') as inp:
                        while True:
                            check();data=inp.read(1024*1024)
                            if not data:break
                            out.write(data)
                out.flush();os.fsync(out.fileno())
            if tmp.stat().st_size!=e.size or hash_file(tmp,check)!=e.digest:raise ValueError('Verification failed / Проверка не пройдена')
            if hash_file(src,check)!=e.source_hash:raise ValueError("Source changed / Источник изменился")
            check();publish(tmp,dst);counts['copied']+=1
        finally:
            tmp.unlink(missing_ok=True)
    return counts


def write_plan(plan,path,lang='ru'):
    p=Path(path).resolve()
    if any(p==r or r in p.parents for r in (plan.source,plan.destination)):raise ValueError('Report must be outside both libraries / Отчёт вне библиотек')
    with p.open('x',encoding='utf-8-sig') as f:
        f.write(('EXPORT PLAN' if lang=='en' else 'ПЛАН ЭКСПОРТА')+'\n'+str(plan.source)+' -> '+str(plan.destination)+'\n')
        labels={'missing':'новый','same':'совпадает','conflict':'конфликт','error':'ошибка'}
        for e in plan.entries:f.write(f'{e.status if lang=="en" else labels[e.status]}\t{e.source}\t{e.target}\t{e.size}\t{e.error}\n')
