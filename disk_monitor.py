"""Read-only disk telemetry. Windows PDH logical/physical counters; no benchmark I/O.
Unavailable counters stay None; disk activity is not inferred from throughput.
"""
import csv, ctypes, os, re, shutil, threading, time, datetime
from pathlib import Path

COUNTERS={'read_bps':'Disk Read Bytes/sec','write_bps':'Disk Write Bytes/sec','idle_pct':'% Idle Time','read_ms':'Avg. Disk sec/Read','write_ms':'Avg. Disk sec/Write','queue':'Current Disk Queue Length'}
FIELDS=('read_bps','write_bps','busy_pct','read_ms','write_ms','queue')

def blank(path=''):
    return dict(path=path,volume=None,physical=None,scope=None,total=None,free=None,**dict.fromkeys(FIELDS))

def capacity(path):
    """Never fall back to a different disk if the configured drive vanished."""
    if not path:return None
    p=Path(path).absolute()
    if os.name=='nt' and (not p.anchor or not Path(p.anchor).exists()):return None
    try:
        while not p.exists() and p!=p.parent:p=p.parent
        if not p.exists():return None
        d=shutil.disk_usage(p);return d.total,d.free
    except OSError:return None

def forecast(total,free,estimated,exported_alloc=0):
    if total is None or free is None or estimated is None:return None
    # Directory allocations are not subtracted: conservative remaining estimate.
    remaining=max(0,estimated-exported_alloc)
    return dict(used=total-free,remaining=remaining,after=free-remaining,other_estimate=max(0,total-free-exported_alloc))

if os.name=='nt':
    from ctypes import wintypes as W
    class VALUE_UNION(ctypes.Union):
        _fields_=[('longValue',W.LONG),('doubleValue',ctypes.c_double),('largeValue',ctypes.c_longlong),('AnsiStringValue',ctypes.c_char_p),('WideStringValue',W.LPWSTR)]
    class VALUE(ctypes.Structure):
        _fields_=[('CStatus',W.DWORD),('value',VALUE_UNION)]
    class ITEM(ctypes.Structure):
        _fields_=[('name',W.LPWSTR),('value',VALUE)]
    class DEVICE_NUMBER(ctypes.Structure):
        _fields_=[('DeviceType',W.DWORD),('DeviceNumber',W.DWORD),('PartitionNumber',W.DWORD)]
    def physical_number(drive):
        # Single basic partition only: reject multi-extent volumes rather than
        # attributing their activity to one arbitrary physical disk.
        k=ctypes.WinDLL('kernel32',use_last_error=True)
        k.CreateFileW.argtypes=[W.LPCWSTR,W.DWORD,W.DWORD,ctypes.c_void_p,W.DWORD,W.DWORD,W.HANDLE];k.CreateFileW.restype=W.HANDLE
        k.DeviceIoControl.argtypes=[W.HANDLE,W.DWORD,ctypes.c_void_p,W.DWORD,ctypes.c_void_p,W.DWORD,ctypes.POINTER(W.DWORD),ctypes.c_void_p];k.DeviceIoControl.restype=W.BOOL
        k.CloseHandle.argtypes=[W.HANDLE];k.CloseHandle.restype=W.BOOL
        h=k.CreateFileW('\\\\.\\'+drive,0,3,None,3,0,None)
        if h in (None,ctypes.c_void_p(-1).value):return None
        try:
            # VOLUME_DISK_EXTENTS has DWORD count followed by aligned DISK_EXTENT.
            class EXTENT(ctypes.Structure):_fields_=[('DiskNumber',W.DWORD),('StartingOffset',ctypes.c_longlong),('ExtentLength',ctypes.c_longlong)]
            class EXTENTS(ctypes.Structure):_fields_=[('count',W.DWORD),('extent',EXTENT)]
            e=EXTENTS();n=W.DWORD()
            if k.DeviceIoControl(h,0x00560000,None,0,ctypes.byref(e),ctypes.sizeof(e),ctypes.byref(n),None) and e.count==1:return int(e.extent.DiskNumber)
            return None
        finally:k.CloseHandle(h)

    class COUNTER_INFO_HEAD(ctypes.Structure):
        _fields_=[('length',W.DWORD),('type',W.DWORD),('version',W.DWORD),('status',W.DWORD),('scale',W.LONG),('default_scale',W.LONG),('user',ctypes.c_size_t),('query_user',ctypes.c_size_t),('path',W.LPWSTR)]

    class PDH:
        def __init__(self,drives=()):
            self.p=ctypes.WinDLL('pdh');self.query=W.HANDLE();self.handles={};self.ready=False
            signatures={'PdhOpenQueryW':[W.LPCWSTR,ctypes.c_size_t,ctypes.POINTER(W.HANDLE)],'PdhAddEnglishCounterW':[W.HANDLE,W.LPCWSTR,ctypes.c_size_t,ctypes.POINTER(W.HANDLE)],'PdhAddCounterW':[W.HANDLE,W.LPCWSTR,ctypes.c_size_t,ctypes.POINTER(W.HANDLE)],'PdhGetCounterInfoW':[W.HANDLE,W.BOOL,ctypes.POINTER(W.DWORD),ctypes.c_void_p],'PdhExpandWildCardPathW':[W.LPCWSTR,W.LPCWSTR,ctypes.c_void_p,ctypes.POINTER(W.DWORD),W.DWORD],'PdhRemoveCounter':[W.HANDLE],'PdhCollectQueryData':[W.HANDLE],'PdhGetFormattedCounterValue':[W.HANDLE,W.DWORD,ctypes.c_void_p,ctypes.POINTER(VALUE)],'PdhCloseQuery':[W.HANDLE]}
            for fn,args in signatures.items():
                f=getattr(self.p,fn);f.argtypes=args;f.restype=W.DWORD
            if self.p.PdhOpenQueryW(None,0,ctypes.byref(self.query)):raise OSError('PDH query unavailable')
            for name,counter in COUNTERS.items():
                # Logical volume counters use explicit, language-neutral instance paths.
                for drive in set(drives):
                    h=W.HANDLE()
                    if not self.p.PdhAddEnglishCounterW(self.query,f'\\LogicalDisk({drive})\\{counter}',0,ctypes.byref(h)):self.handles['LogicalDisk',drive,name]=h
                # Microsoft documents explicit localization and wildcard expansion
                # before adding physical instances to the query.
                h=W.HANDLE()
                if self.p.PdhAddEnglishCounterW(self.query,f'\\PhysicalDisk(*)\\{counter}',0,ctypes.byref(h)):continue
                try:
                    size=W.DWORD();r=self.p.PdhGetCounterInfoW(h,False,ctypes.byref(size),None)
                    if r!=0x800007D2 or not size.value or size.value>1_000_000:continue
                    buf=ctypes.create_string_buffer(size.value)
                    if self.p.PdhGetCounterInfoW(h,False,ctypes.byref(size),buf):continue
                    path=COUNTER_INFO_HEAD.from_buffer(buf).path;count=W.DWORD()
                    if not path or self.p.PdhExpandWildCardPathW(None,path,None,ctypes.byref(count),0)!=0x800007D2 or not count.value or count.value>1_000_000:continue
                    paths=ctypes.create_unicode_buffer(count.value)
                    if self.p.PdhExpandWildCardPathW(None,path,paths,ctypes.byref(count),0):continue
                    for full in paths[:].split('\0'):
                        match=re.search(r'\(([^()]*)\)\\[^\\]+$',full)
                        if not match or not re.match(r'^\d+(?:\s|$)',match[1]):continue
                        ch=W.HANDLE()
                        if not self.p.PdhAddCounterW(self.query,full,0,ctypes.byref(ch)):self.handles['PhysicalDisk',match[1],name]=ch
                finally:self.p.PdhRemoveCounter(h)
        def collect(self):
            if self.p.PdhCollectQueryData(self.query):return {}
            if not self.ready:self.ready=True;return {}
            result={}
            for (obj,instance,name),h in self.handles.items():
                value=VALUE()
                if self.p.PdhGetFormattedCounterValue(h,0x200,None,ctypes.byref(value)):continue
                v=value.value.doubleValue
                if value.CStatus in (0,1) and 0<=v<float('inf'):result.setdefault(obj,{}).setdefault(instance,{})[name]=v
            return result
        def close(self):
            if self.query:self.p.PdhCloseQuery(self.query);self.query=W.HANDLE()


def select_counters(data,drive,number):
    physical=data.get('PhysicalDisk',{})
    match=[(k,v) for k,v in physical.items() if number is not None and re.match(r'^'+str(number)+r'(?:\s|$)',k)]
    if len(match)==1:scope='physical';identity=match[0][0];values=match[0][1]
    else:scope='logical';identity=None;values=next((v for k,v in data.get('LogicalDisk',{}).items() if k.casefold()==drive.casefold()),{})
    out=dict.fromkeys(FIELDS)
    for k in ('read_bps','write_bps','queue'):out[k]=values.get(k)
    if 'idle_pct' in values:out['busy_pct']=max(0,min(100,100-values['idle_pct']))
    for k in ('read_ms','write_ms'):
        if k in values:out[k]=1000*values[k]
    return scope if values else None,identity,out

class Monitor:
    """One daemon samples both disks, keeping Tk responsive and avoiding extra I/O."""
    def __init__(self):
        self.lock=threading.Lock();self.paths=('','');self.sample=None;self.stop=threading.Event();self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def set_paths(self,src,dst):
        with self.lock:self.paths=(src,dst)
    def latest(self):
        with self.lock:return self.sample
    def close(self):self.stop.set()
    def run(self):
        pdh=None;mapping={};last_map=0;previous_paths=None;metadata={};last_meta=0
        try:
            while not self.stop.is_set():
                with self.lock:paths=self.paths
                now=time.monotonic();data={}
                if os.name=='nt':
                    try:
                        if pdh is None or paths!=previous_paths:
                            if pdh:pdh.close()
                            pdh=PDH([os.path.splitdrive(p)[0] for p in paths if re.fullmatch('[A-Za-z]:',os.path.splitdrive(p)[0])])
                        data=pdh.collect()
                    except (OSError,AttributeError,ValueError,ctypes.ArgumentError):
                        if pdh:pdh.close();pdh=None
                    if paths!=previous_paths or now-last_map>=15:
                        mapping={};last_map=now
                        for p in paths:
                            drive=os.path.splitdrive(p)[0]
                            if re.fullmatch('[A-Za-z]:',drive):
                                try:mapping[drive]=physical_number(drive)
                                except OSError:pass
                if paths!=previous_paths or now-last_meta>=10:
                    metadata={};last_meta=now
                    from dashboard import volume_info
                    for p in paths:
                        if p and capacity(p):
                            try:metadata[p]=volume_info(p)
                            except Exception:pass
                previous_paths=paths;out=[]
                for p in paths:
                    v=blank(p);cap=capacity(p)
                    if cap:
                        v.update({k:val for k,val in metadata.get(p,{}).items() if k in ('cluster','fs','serial','label')});v['total'],v['free']=cap
                        if os.name=='nt':
                            drive=os.path.splitdrive(p)[0];v['volume']=drive;v['physical']=mapping.get(drive)
                            scope,identity,counters=select_counters(data,drive,v['physical']);v.update(counters);v['scope']=scope
                            if identity is not None:v['physical_instance']=identity
                    out.append(v)
                with self.lock:self.sample=(now,out[0],out[1])
                self.stop.wait(max(.2,1-(time.monotonic()-now)))
        finally:
            if pdh:pdh.close()

CSV_FIELDS=('time','phase','source_path','target_path','source_scope','target_scope','source_volume','target_volume','source_physical','target_physical','target_fs','target_cluster',*('source_'+k for k in FIELDS),*('target_'+k for k in FIELDS),'target_total','target_free','target_used','exported_bytes','exported_allocated','planned_remaining_estimate','free_after_estimate','other_and_fs_estimate','cpu_pct','system_ram_pct','books_per_s','decoded_bps','export_bps','reserve_bytes','pending_tasks','queue_bytes','bottleneck')
def append_csv(path,phase,source,target,metrics,projection,cpu,bottleneck):
    row=dict(time=datetime.datetime.now().isoformat(timespec='seconds'),phase=phase,source_path=source['path'],target_path=target['path'],target_total=target['total'],target_free=target['free'],target_used=(target['total']-target['free']) if target['total'] is not None else None,exported_bytes=metrics.get('exported_bytes'),exported_allocated=metrics.get('exported_allocated'),cpu_pct=cpu,system_ram_pct=metrics.get('system_ram_pct'),books_per_s=metrics.get('books_per_s'),decoded_bps=metrics.get('decoded_bps'),export_bps=metrics.get('export_bps'),reserve_bytes=metrics.get('reserve_bytes'),target_fs=target.get('fs'),target_cluster=target.get('cluster'),pending_tasks=metrics.get('pending_count'),queue_bytes=metrics.get('queue_bytes'),bottleneck=bottleneck)
    for role,d in [('source',source),('target',target)]:
        for k in ('scope','physical','volume',*FIELDS):row[role+'_'+k]=d.get(k)
    if projection:row.update(planned_remaining_estimate=projection['remaining'],free_after_estimate=projection['after'],other_and_fs_estimate=projection['other_estimate'])
    path=Path(path);fresh=not path.exists() or path.stat().st_size==0
    with path.open('a',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=CSV_FIELDS,delimiter=';')
        if fresh:w.writeheader()
        w.writerow(row)
