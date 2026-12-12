"""Read-only INPX search and independent, non-overwriting FB2 export."""
import os, zipfile, tempfile, shutil
from pathlib import Path
from dataclasses import dataclass
from engine import Stop, discover, parse, metadata, make_path, zip_book, sha, key, clean, shorten
from migration import publish_new
MAX=64*1024**2
@dataclass(frozen=True)
class Book:
    archive:str; member:str; author:str; title:str; series:str; number:str; genres:str; language:str

def search(index, query, stop, limit=1000):
    terms=key(query).split()
    if not terms:raise ValueError('Enter a search query / Введите запрос')
    results=[]
    with zipfile.ZipFile(index) as z:
        for info in z.infolist():
            if not info.filename.lower().endswith('.inp'):continue
            archive=Path(info.filename).stem+'.zip'
            with z.open(info) as f:
                for raw in f:
                    if stop.is_set():raise Stop()
                    p=raw.decode('utf-8-sig','replace').rstrip('\r\n').split('\x04')
                    if len(p)<12:continue
                    b=Book(archive,Path(p[5]).stem,p[0],p[2],p[3],p[4],p[1],p[11])
                    text=key(' '.join(vars(b).values()).replace(',', ' ').replace(':',' '))
                    if all(t in text for t in terms):
                        if len(results)>=limit:return results,True
                        results.append(b)
    return results,False

def export(source,destination,books,fmt,structured,stop,reserve=128*1024**2,managed=None):
    src=Path(source).resolve();dst=Path(destination).resolve()
    if not src.is_dir() or not dst.is_dir():raise ValueError('Source/destination folder unavailable / Папка недоступна')
    if dst==Path(dst.anchor) or dst.is_mount():raise ValueError('Use a separate folder / Выберите отдельную папку')
    if src==dst or src in dst.parents or dst in src.parents:raise ValueError('Source and destination overlap / Папки пересекаются')
    if managed:
        m=Path(managed).resolve()
        if m==dst or m in dst.parents or dst in m.parents:raise ValueError('Choose a folder outside the managed library / Выберите папку вне управляемой библиотеки')
    if fmt not in ('fb2','fb2.zip'):raise ValueError('Unsupported format')
    archives={}
    for p in discover(src):
        if stop.is_set():raise Stop()
        if p.suffix.lower()=='.zip':archives.setdefault(p.name.casefold(),[]).append(p)
    done=[];errors=[];used=set()
    for b in books:
        if stop.is_set():raise Stop()
        try:
            paths=archives.get(b.archive.casefold(),[])
            if len(paths)!=1:raise ValueError('Archive missing or ambiguous / Архив отсутствует или неоднозначен')
            with zipfile.ZipFile(paths[0]) as z:
                matches=[i for i in z.infolist() if i.filename.lower().endswith('.fb2') and Path(i.filename).stem.casefold()==b.member.casefold()]
                if len(matches)!=1:raise ValueError('Member missing or ambiguous / Книга отсутствует или неоднозначна')
                if matches[0].file_size>MAX:raise ValueError('FB2 exceeds 64 MiB')
                with z.open(matches[0]) as f:raw=f.read(MAX+1)
                if len(raw)>MAX:raise ValueError('FB2 exceeds 64 MiB')
            m=metadata(parse(raw),dict(authors=b.author,title=b.title,series=b.series,num=b.number,lang=b.language))
            ext='.'+fmt
            rel=make_path(m,sha(raw),dst,set(),used,extension=ext) if structured else shorten(clean(m['author']+' - '+m['title']),120,suffix=ext)
            target=dst/rel
            if not target.resolve().is_relative_to(dst):raise ValueError('Unsafe path / Небезопасный путь')
            target.parent.mkdir(parents=True,exist_ok=True)
            data=raw if fmt=='fb2' else zip_book(raw,6)
            if target.exists():raise FileExistsError(str(target))
            if shutil.disk_usage(dst).free<len(data)+reserve:raise OSError('Insufficient free space / Недостаточно места')
            fd,tmp=tempfile.mkstemp(prefix='.fb2-select-',suffix='.partial',dir=target.parent)
            try:
                with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
                if Path(tmp).read_bytes()!=data:raise OSError('Verification failed')
                if stop.is_set():raise Stop()
                publish_new(Path(tmp),target);done.append(str(target))
            finally:Path(tmp).unlink(missing_ok=True)
        except Stop:raise
        except Exception as e:errors.append(f'{b.title}: {e}')
    return done,errors
