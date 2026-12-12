"""Actual filesystem catalogue, no database required; atomic publication."""
import os,tempfile
from pathlib import Path
from library_audit import is_link

def supported(p):return str(p).lower().endswith(('.fb2','.fb2.zip','.epub','.pdf'))

def write_catalog(root,output,tick=lambda:None,lang="ru"):
    root=Path(root).resolve();output=Path(output).resolve()
    if not root.is_dir():raise ValueError('Нет папки библиотеки')
    if supported(output):raise ValueError('Отчёт не должен заменять книгу')
    output.parent.mkdir(parents=True,exist_ok=True);count=0;size=0
    fd,tmp=tempfile.mkstemp(prefix='.catalog-',dir=output.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='\n') as f:
            f.write(('LIBRARY CATALOG' if lang=='en' else 'КАТАЛОГ БИБЛИОТЕКИ')+'\n'+str(root)+'\n\n')
            def walk(folder,depth):
                nonlocal count,size
                tick()
                with os.scandir(folder) as it: entries=sorted(it,key=lambda e:(not e.is_dir(follow_symlinks=False),e.name.casefold(),e.name))
                for e in entries:
                    tick();p=Path(e.path)
                    if p==output or p==Path(tmp) or is_link(p):continue
                    if e.is_dir(follow_symlinks=False):
                        f.write('  '*depth+'[+] '+e.name+'\n');walk(p,depth+1)
                    elif e.is_file(follow_symlinks=False) and supported(p):
                        n=e.stat(follow_symlinks=False).st_size;count+=1;size+=n;f.write('  '*depth+'- '+e.name+' | '+str(n)+(' bytes\n' if lang=='en' else ' байт\n'))
            walk(root,0);f.write(f'\nBooks: {count}\nSize (bytes): {size}\n' if lang=='en' else f'\nВсего книг: {count}\nОбъём (байт): {size}\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,output)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return count,size
