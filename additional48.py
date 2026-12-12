"""Isolated supplementary import; originals are never rewritten."""
import os, hashlib, tempfile, zipfile, json, shutil
from pathlib import Path
from formats47 import EpubBook, PdfBook, sha, xml, local, member
from library_audit import is_link
from engine import folder_name, shorten, clean
from lxml import etree as ET


def publish(tmp, target):
    with open(tmp,'r+b') as f: os.fsync(f.fileno())
    if os.name=='nt': os.rename(tmp,target) # fails if target exists
    else: os.link(tmp,target)


def metadata(p):
    if p.suffix.lower()=='.epub':
        with zipfile.ZipFile(p) as z:
            names=z.namelist()
            if len(names)!=len(set(names)): raise ValueError('Дубли путей EPUB')
            def read(n):
                if z.getinfo(n).file_size>16*1024**2: raise ValueError('Слишком большой XML EPUB')
                return z.read(n)
            if read('mimetype')!=b'application/epub+zip': raise ValueError('mimetype EPUB')
            opf=member('',next(x.get('full-path') for x in xml(read('META-INF/container.xml')).iter() if local(x)=='rootfile'))
            root=xml(read(opf)); base=__import__('posixpath').dirname(opf)
            items={x.get('id'):x.get('href') for x in root.iter() if local(x)=='item'}
            spine=[x.get('idref') for x in root.iter() if local(x)=='itemref']
            if not spine: raise ValueError('Пустой spine EPUB')
            for ident in spine: z.getinfo(member(base,items[ident]))
            if sum(x.file_size for x in z.infolist())>2*1024**3: raise ValueError('Лимит распакованного EPUB 2 ГиБ')
            if z.testzip() is not None: raise ValueError('CRC EPUB')
            return {k:next((x.text for x in root.iter() if local(x)==tag and x.text),'') for k,tag in [('title','title'),('author','creator'),('language','language')]}
    b=PdfBook(p)
    try:
        m=b.doc.get_metadata_dict(); return {'title':m.get('Title',''),'author':m.get('Author',''),'pages':b.count}
    finally:b.close()


def import_collection(source,dest,tick=lambda:None):
    source=Path(source).resolve(); dest=Path(dest).resolve()
    if not source.is_dir() or source==dest or source in dest.parents or dest in source.parents: raise ValueError('Нужны раздельные папки')
    if dest.exists(): raise FileExistsError('Выберите новую, несуществующую папку дополнительной коллекции')
    dest.parent.mkdir(parents=True,exist_ok=True)
    counts={'copied':0,'duplicates':0,'errors':0}; seen=set()
    with tempfile.TemporaryDirectory(prefix='.additional-',dir=dest.parent) as d:
        stage=Path(d)/'collection';stage.mkdir()
        with (stage/'Импорт.jsonl').open('w',encoding='utf-8') as log:
            def one(p,label,m):
                tick(); h=sha(p); tick()
                if h in seen: counts['duplicates']+=1; log.write(json.dumps({'source':label,'status':'duplicate','sha256':h},ensure_ascii=False)+'\n');return
                author=folder_name(m.get('author') or 'Автор не определён'); title=shorten(clean(m.get('title') or p.stem),65)
                out=stage/author/(title+' ['+h[:16]+']'+p.suffix.lower());out.parent.mkdir(exist_ok=True)
                if out.exists():raise FileExistsError(out)
                with p.open('rb') as f,out.open('xb') as g:
                    while True:
                        tick(); block=f.read(1024*1024)
                        if not block:break
                        g.write(block)
                    g.flush();os.fsync(g.fileno())
                if sha(out)!=h:raise IOError('Ошибка контрольной суммы')
                seen.add(h);counts['copied']+=1;log.write(json.dumps({'source':label,'path':out.relative_to(stage).as_posix(),'sha256':h,'metadata':m,'status':'copied'},ensure_ascii=False)+'\n')
            def fail(e):raise e
            for folder,dirs,files in os.walk(source,followlinks=False,onerror=fail):
                dirs[:]=sorted(x for x in dirs if not is_link(Path(folder)/x))
                for name in sorted(files):
                    tick();p=Path(folder)/name
                    if is_link(p) or not p.is_file():continue
                    if p.suffix.lower() not in ('.epub','.pdf'):continue
                    # Any write failure or cancellation aborts the staged collection.
                    try: m=metadata(p)
                    except (ValueError,zipfile.BadZipFile,KeyError,StopIteration,ET.XMLSyntaxError,RuntimeError) as e:
                        counts['errors']+=1;log.write(json.dumps({'source':str(p.relative_to(source)),'status':'error','error':str(e)},ensure_ascii=False)+'\n');continue
                    one(p,str(p.relative_to(source)),m)
        tick()
        if dest.exists():raise FileExistsError(dest)
        stage.rename(dest)
    return {**counts, "destination":str(dest)}
