"""Publish expected, registered SHA-256 sums, never bless changed files."""
import os, re, tempfile
from pathlib import Path, PureWindowsPath

def write_checksums(db, output, tick=lambda:None):
    from engine import safe_relative
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.sha256-',dir=output.parent)
    n=0
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:
            for path,digest in db.execute('SELECT path,digest FROM exports ORDER BY path'):
                tick();safe_relative(path)
                if not re.fullmatch('[0-9a-f]{64}',digest):raise ValueError('Некорректная SHA-256 в базе: '+path)
                name=PureWindowsPath(path).as_posix()
                escaped=name.replace('\\','\\\\').replace('\n','\\n').replace('\r','\\r')
                f.write(('\\' if escaped!=name else '')+digest+' *'+escaped+'\n');n+=1
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,output)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return n
