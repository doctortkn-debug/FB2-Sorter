"""Bounded sequential write/read diagnostic; not a library throughput prediction."""
import hashlib, os, shutil, tempfile, time
from pathlib import Path
from engine import volume_identity
from library_audit import is_link


def benchmark(folder, mib=64, reserve=5_000_000_000, tick=lambda:None):
    folder=Path(folder)
    if not folder.is_dir() or is_link(folder):raise ValueError('Select an ordinary directory')
    folder=folder.resolve();mib=int(mib)
    if not 1<=mib<=256 or reserve<0:raise ValueError('Invalid test size or reserve')
    ident=volume_identity(folder);size=mib*1024**2
    def check():
        tick()
        if not folder.is_dir() or volume_identity(folder)!=ident:raise ValueError('Target volume changed')
    check()
    if shutil.disk_usage(folder).free<size+reserve:raise OSError('Insufficient free space')
    data=os.urandom(1024**2);expected=hashlib.sha256();actual=hashlib.sha256()
    fd,name=tempfile.mkstemp(prefix='.fb2-benchmark-',suffix='.partial',dir=folder);p=Path(name)
    try:
        with os.fdopen(fd,'wb') as f:
            start=time.perf_counter()
            for _ in range(mib):
                check();f.write(data);expected.update(data)
            f.flush();os.fsync(f.fileno());write=max(time.perf_counter()-start,1e-9)
        start=time.perf_counter()
        with p.open('rb') as f:
            while True:
                check();b=f.read(1024**2)
                if not b:break
                actual.update(b)
        read=max(time.perf_counter()-start,1e-9)
        if expected.digest()!=actual.digest():raise IOError('SHA-256 mismatch')
        return dict(bytes=size,write_seconds=write,read_seconds=read,write_MB_s=size/write/1e6,read_MB_s=size/read/1e6,read_may_be_cached=True,sha256_ok=True)
    finally:
        # Do not delete anything on a substituted volume.
        if folder.is_dir() and volume_identity(folder)==ident:
            p.unlink(missing_ok=True)
