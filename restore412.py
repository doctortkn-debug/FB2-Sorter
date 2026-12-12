"""Restore a snapshot to a NEW state directory after checking every registered file.
No book writes; requires exclusive access to snapshot and target during restore.
"""
import contextlib, json, os, re, shutil, sqlite3, tempfile, time
from pathlib import Path
from engine import volume_identity, setcfg, VERSION
from library_audit import checked_path, is_link, path_key
from migration import backup_database, inspect_database
from sync49 import hash_file
from maintenance46 import separate


def restore_snapshot(snapshot, root, state, tick=lambda:None, progress=None, lang='ru'):
    snapshot,root,state=map(Path,(snapshot,root,state))
    if any(not p.is_dir() or is_link(p) for p in (snapshot,root)):
        raise ValueError('Snapshot and library must be ordinary directories')
    root,state=separate(root,state); snapshot=snapshot.resolve()
    if state.exists() or state.is_relative_to(snapshot) or snapshot.is_relative_to(state):
        raise ValueError('Choose a new separate state directory')
    if snapshot.is_relative_to(root) or root.is_relative_to(snapshot):
        raise ValueError('Snapshot must be outside library')
    if os.name=='nt' and state.anchor.casefold()==root.anchor.casefold():
        raise ValueError('Choose a working database on a different drive')
    manifest=json.loads((snapshot/'library.json').read_text(encoding='utf-8'))
    if manifest.get('kind')!='project_snapshot' or (snapshot/'intent.json').exists():
        raise ValueError('Not a clean project snapshot')
    dbfile=snapshot/'state.sqlite3'
    if is_link(dbfile):raise ValueError('Linked database refused')
    ident=volume_identity(root)
    def check():
        tick()
        if not root.is_dir() or is_link(root) or volume_identity(root)!=ident:raise ValueError('Target volume changed')
    state.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='.restore-',dir=state.parent))
    try:
        backup_database(dbfile,tmp/'state.sqlite3',progress)
        info=inspect_database(tmp/'state.sqlite3')
        if info['version']!=VERSION or not info['exports'] or info['destination']!=manifest.get('library'):
            raise ValueError('Snapshot version, destination or export count invalid')
        count=0
        with contextlib.closing(sqlite3.connect(tmp/'state.sqlite3')) as db:
            cfg=dict(db.execute('SELECT k,v FROM config'))
            source=Path(cfg['source']).resolve() if cfg.get('source') else None
            if not source or source==root or source.is_relative_to(root) or root.is_relative_to(source) or state.is_relative_to(source):
                raise ValueError('Source, state and target must be separate')
            db.create_function('path_key',1,path_key,deterministic=True)
            if db.execute('SELECT path_key(path) FROM exports GROUP BY path_key(path) HAVING count(*)>1 LIMIT 1').fetchone():
                raise ValueError('Ambiguous paths in database')
            for rel,size,digest in db.execute('SELECT path,size,digest FROM exports ORDER BY path'):
                check()
                if not re.fullmatch('[0-9a-f]{64}',digest or ''):raise ValueError('Invalid registered SHA-256')
                p=checked_path(root,rel)
                if not p.is_file() or p.stat().st_size!=size or hash_file(p,check)!=digest:
                    raise ValueError('Missing or changed book: '+rel)
                count+=1
            setcfg(db,'destination',str(root));setcfg(db,'destination_volume',ident);db.commit()
        for name in ('author_aliases.json','reader.sqlite3'):
            p=snapshot/name
            if p.is_file() and not is_link(p):
                check()
                if name.endswith('.sqlite3'):backup_database(p,tmp/name,progress)
                else:shutil.copyfile(p,tmp/name)
        result={'kind':'restored_project','source':str(source),'destination':str(root),'state':str(state),'verified_exports':count,'snapshot':str(snapshot),'source_unchanged':True,'created':time.time()}
        (tmp/'restore.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        (tmp/'Restore.txt').write_text((f'Verified registered files: {count}\nNew destination: {root}\nSource archives unchanged. Select this state manually; run verification before updating. Unregistered files and pending plans not checked.\n' if lang=='en' else f'Проверено зарегистрированных файлов: {count}\nНовое назначение: {root}\nИсточник не изменён. Выберите рабочую папку вручную; перед обновлением выполните проверку. Незарегистрированные файлы и незавершённый план не проверены.\n'),encoding='utf-8-sig')
        check()
        if state.exists():raise FileExistsError(state)
        tmp.rename(state)
        return result
    finally:
        if tmp.exists():shutil.rmtree(tmp)
