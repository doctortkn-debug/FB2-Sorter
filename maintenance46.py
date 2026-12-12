"""Read-only library inventories and portable, non-overwriting project snapshots."""
import contextlib, hashlib, json, os, sqlite3, tempfile, shutil, time
from pathlib import Path
from migration import backup_database, inspect_database, legacy_lock
from library_audit import is_link, path_key
from catalog41 import supported, write_catalog


def separate(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    if not root.is_dir() or root == output or root in output.parents or output in root.parents:
        raise ValueError('Папки библиотеки и отчётов должны быть раздельными')
    return root, output


def inventory(root, output, tick=lambda: None):
    """Standalone baseline, not an engine state or proof of original integrity."""
    root, output = separate(root, output)
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.inventory-', dir=output.parent); os.close(fd)
    count = size = 0
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as db:
            db.executescript('CREATE TABLE files(path TEXT PRIMARY KEY, key TEXT NOT NULL, size INTEGER, digest TEXT); CREATE INDEX file_key ON files(key); CREATE TABLE info(k TEXT PRIMARY KEY,v TEXT);')
            def fail(e): raise e
            for folder, dirs, files in os.walk(root, followlinks=False, onerror=fail):
                tick(); dirs[:] = sorted(d for d in dirs if not is_link(Path(folder)/d))
                for name in sorted(files):
                    tick(); p = Path(folder)/name
                    if not supported(p) or is_link(p) or not p.is_file(): continue
                    before = p.stat(); h = hashlib.sha256()
                    with p.open('rb') as f:
                        while True:
                            tick(); b = f.read(1024*1024)
                            if not b: break
                            h.update(b)
                    after = p.stat()
                    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino): raise ValueError('Файл изменился: '+str(p))
                    rel = p.relative_to(root).as_posix()
                    db.execute('INSERT INTO files VALUES(?,?,?,?)',(rel,path_key(rel),before.st_size,h.hexdigest())); count+=1; size+=before.st_size
            db.executemany('INSERT INTO info VALUES(?,?)',[('root',str(root)),('kind','observed_inventory_not_verified'),('created',str(time.time()))]); db.commit()
        if output.exists(): raise FileExistsError(output)
        os.replace(tmp,output)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return {'books':count,'bytes':size,'path':str(output)}


def compare(left,right,output,tick=lambda:None,lang="ru"):
    """Compare observed byte hashes by exact relative path; no book modifications."""
    left,right,output=map(lambda p:Path(p).resolve(),(left,right,output))
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.compare-',dir=output.parent)
    counts={'only_left':0,'only_right':0,'changed':0,'same':0}
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig') as f, contextlib.closing(sqlite3.connect(':memory:',uri=True)) as db:
            for alias,p in [('a',left),('b',right)]: db.execute('ATTACH DATABASE ? AS '+alias,(p.as_uri()+'?mode=ro',))
            f.write('Comparison by relative paths and file SHA-256; books unchanged.\n' if lang=='en' else 'Сравнение по относительным путям и SHA-256 файлов; без изменений книг.\n')
            for status,sql in [('only_left','SELECT a.path FROM a.files a LEFT JOIN b.files b ON a.path=b.path WHERE b.path IS NULL'),('only_right','SELECT b.path FROM b.files b LEFT JOIN a.files a ON a.path=b.path WHERE a.path IS NULL'),('changed','SELECT a.path FROM a.files a JOIN b.files b ON a.path=b.path WHERE a.digest<>b.digest'),('same','SELECT a.path FROM a.files a JOIN b.files b ON a.path=b.path WHERE a.digest=b.digest')]:
                f.write('\n'+status+'\n')
                for (p,) in db.execute(sql):
                    tick(); counts[status]+=1
                    if status!='same': f.write(json.dumps(p,ensure_ascii=False)+'\n')
            f.write('\n'+json.dumps(counts,ensure_ascii=False)); f.flush(); os.fsync(f.fileno())
        if output.exists(): raise FileExistsError(output)
        os.replace(tmp,output)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return counts


def snapshot(root,state,reader=None,tick=lambda:None,progress=None):
    root,state=separate(root,state)
    parent=root.parent/'_FB2_Sorter'; separate(root,parent)
    if parent.exists() and is_link(parent): raise ValueError('Ссылка вместо папки резервирования')
    parent.mkdir(exist_ok=True)
    final=parent/('snapshot-'+str(time.time_ns())); tmp=Path(tempfile.mkdtemp(prefix='.partial-',dir=parent))
    try:
        with legacy_lock(state):
            if (state/'intent.json').exists(): raise ValueError('Сначала завершите восстановление журнала записи')
            tick(); backup_database(state/'state.sqlite3',tmp/'state.sqlite3',progress)
            info=inspect_database(tmp/'state.sqlite3')
            if not info['destination'] or Path(info['destination']).resolve()!=root: raise ValueError('База относится к другой библиотеке')
            if reader and Path(reader).is_file(): backup_database(reader,tmp/'reader.sqlite3',progress)
            for name in ('SHA256SUMS.txt','Каталог библиотеки.txt','Library catalog.txt','settings_snapshot.json','verification.json','author_aliases.json'):
                p=state/name
                if p.is_file() and not is_link(p): tick(); shutil.copyfile(p,tmp/name)
            (tmp/'library.json').write_text(json.dumps({'kind':'project_snapshot','library':str(root),'database':info,'warning':'Привязка к исходному тому и путям сохранена; перенос на другой том не автоматический.'},ensure_ascii=False,indent=2),encoding='utf-8')
            tick(); tmp.rename(final)
        return str(final)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
