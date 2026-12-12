"""Optional read-only SMART and bounded real-book diagnostic."""
import hashlib,json,os,re,shutil,sqlite3,subprocess,tempfile,time,zipfile
from pathlib import Path
from reader41 import read_payload
from engine import volume_identity,parse,validate_binaries
from library_audit import is_link


def smart(device, runner=subprocess.run):
    # Explicit device selection: never guess a disk from a drive letter.
    if not re.fullmatch(r'(?:/dev/(?:sd[a-z]+|nvme\d+(?:n\d+)?|pd\d+|hd[a-z]+)|/dev/physicaldrive\d+)',device,re.I):
        raise ValueError('Unsupported SMART device identifier')
    exe=shutil.which('smartctl')
    if not exe:raise RuntimeError('smartctl not found; install smartmontools and add it to PATH')
    proc=runner([exe,'-j','-a',device],capture_output=True,timeout=25,check=False)
    try: d=json.loads(proc.stdout)
    except (ValueError,TypeError) as e:raise RuntimeError('SMART JSON unavailable') from e
    if not isinstance(d,dict):raise RuntimeError('Invalid SMART response')
    # Bits 0–2 indicate command/open/read errors; other bits may report health failures.
    code=proc.returncode
    if code<0 or code&7:raise RuntimeError('SMART query incomplete or device unavailable (exit %s)'%code)
    status=d.get('smart_status',{}).get('passed')
    attrs={a.get('id'):a.get('raw',{}).get('value') for a in d.get('ata_smart_attributes',{}).get('table',[])}
    nvme=d.get('nvme_smart_health_information_log',{})
    return dict(device=device,model=d.get('model_name'),passed=status if isinstance(status,bool) else None,
        temperature_c=d.get('temperature',{}).get('current',nvme.get('temperature')),
        power_on_hours=d.get('power_on_time',{}).get('hours',nvme.get('power_on_hours')),
        ata_raw_reallocated=attrs.get(5),ata_raw_pending=attrs.get(197),ata_raw_uncorrectable=attrs.get(198),ata_raw_crc=attrs.get(199),
        nvme_percentage_used=nvme.get('percentage_used'),nvme_media_errors=nvme.get('media_errors'),exit_status=code,
        note='ATA raw values are vendor-specific; missing values are unknown. SMART cannot guarantee disk health.')


def books_benchmark(paths,folder,level=6,batch=1,reserve=5_000_000_000,tick=lambda:None):
    paths=[Path(x) for x in paths];folder=Path(folder)
    if not 1<=len(paths)<=32 or batch not in (1,16,64) or level not in (1,6,9) or reserve<0:raise ValueError('Invalid diagnostic options')
    if not folder.is_dir() or is_link(folder):raise ValueError('Select an ordinary test directory')
    folder=folder.resolve();ident=volume_identity(folder)
    def check():
        tick()
        if not folder.is_dir() or volume_identity(folder)!=ident:raise OSError('Target volume changed')
    times=dict(read_parse=0.,compress_write=0.,verify=0.,sqlite=0.)
    raw_bytes=zip_bytes=0; commits=0
    check()
    if shutil.disk_usage(folder).free<reserve+80*1024**2:raise OSError('Insufficient free space')
    work=Path(tempfile.mkdtemp(prefix='.fb2-book-benchmark-',dir=folder));db=None
    started=time.perf_counter()
    try:
        db=sqlite3.connect(work/'test.sqlite3');db.execute('PRAGMA synchronous=FULL');db.execute('CREATE TABLE books (id INTEGER PRIMARY KEY, sha TEXT)');db.commit()
        for i,src in enumerate(paths):
            check();t=time.perf_counter();raw=read_payload(src);validate_binaries(parse(raw));digest=hashlib.sha256(raw).hexdigest();times['read_parse']+=time.perf_counter()-t
            if raw_bytes+len(raw)>256*1024**2:raise ValueError('Sample exceeds 256 MiB unpacked')
            if shutil.disk_usage(folder).free<reserve+len(raw)*2+1024**2:raise OSError('Insufficient free space')
            check();t=time.perf_counter();p=work/f'{i}.fb2.zip'
            with zipfile.ZipFile(p,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=level) as z:z.writestr('book.fb2',raw)
            with p.open('r+b') as f:os.fsync(f.fileno())
            times['compress_write']+=time.perf_counter()-t
            check();t=time.perf_counter()
            if hashlib.sha256(read_payload(p)).hexdigest()!=digest:raise IOError('SHA-256 mismatch')
            times['verify']+=time.perf_counter()-t;raw_bytes+=len(raw);zip_bytes+=p.stat().st_size
            t=time.perf_counter();db.execute('INSERT INTO books VALUES (?,?)',(i,digest))
            if (i+1)%batch==0 or i+1==len(paths):db.commit();commits+=1
            times['sqlite']+=time.perf_counter()-t
            check();p.unlink()
        return dict(books=len(paths),raw_bytes=raw_bytes,zip_bytes=zip_bytes,level=level,batch=batch,commits=commits,seconds=time.perf_counter()-started,phase_seconds=times,sha256_ok=True,note='Sample diagnostic only; not the production writer or full-library ETA; reads may be cached.')
    finally:
        if db is not None:db.close()
        if folder.is_dir() and volume_identity(folder)==ident:shutil.rmtree(work)
