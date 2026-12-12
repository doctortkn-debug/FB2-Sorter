"""Non-destructive FB2 <-> FB2.ZIP conversion of individual files."""
import hashlib,os,tempfile,zipfile,shutil
from pathlib import Path
from reader41 import read_payload

def convert(source,target,level=6):
    source=Path(source).resolve();target=Path(target).absolute()
    if target.exists() or target.is_symlink():raise FileExistsError('Файл назначения уже существует')
    if level not in (1,6,9):raise ValueError('Уровень сжатия: 1, 6 или 9')
    zipped=source.name.lower().endswith('.fb2.zip');outzip=target.name.lower().endswith('.fb2.zip')
    if zipped==outzip or (not outzip and target.suffix.lower()!='.fb2'):raise ValueError('Поддерживается только FB2 ↔ FB2.ZIP')
    raw=read_payload(source);digest=hashlib.sha256(raw).hexdigest()
    from engine import parse,validate_binaries
    validate_binaries(parse(raw))
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.fb2-convert-',dir=target.parent) as d:
        tmp=Path(d)/target.name
        if outzip:
            with zipfile.ZipFile(tmp,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=level) as z:z.writestr(source.name,raw)
        else:tmp.write_bytes(raw)
        if read_payload(tmp)!=raw:raise IOError('Проверка содержимого не пройдена')
        with tmp.open('r+b') as f:os.fsync(f.fileno())
        if os.name=='nt':os.rename(tmp,target)
        else:os.link(tmp,target)
    return digest,target.stat().st_size
