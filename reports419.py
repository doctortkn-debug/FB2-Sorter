"""English companion reports. Preserve all original bibliographic data and raw diagnostic reasons."""
import html,json,os,tempfile
from pathlib import Path

def atomic_text(path, lines):
    fd,tmp=tempfile.mkstemp(prefix='.report-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig') as f:
            for line in lines:f.write(line)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def english_reports(db,state,src,dst,version):
    state=Path(state)
    def summary():
        yield f'FB2 Sorter v{version} — project summary\nSource: {src}\nDestination: {dst}\n\n'
        yield 'Status | Original diagnostic reason | Records | Bytes\n'
        for status,reason,n,size in db.execute('SELECT status,reason,COUNT(*),SUM(size) FROM books GROUP BY status,reason'):
            yield f'{status} | {reason or "—"} | {n:,} | {size or 0:,}\n'
        p=state/'plan.json'
        if p.exists():
            d=json.loads(p.read_text(encoding='utf-8'))
            yield '\nLast successfully calculated plan (may be older than the current operation):\n'
            for key,label in [('books','Books'),('historical_books','Historical books'),('duplicates','Duplicates'),('baseline','Before optimization (bytes)'),('estimated','Estimated allocated bytes'),('budget','Budget (bytes)'),('cluster','Allocation unit (bytes)'),('output_format','Output format')]:
                if key in d:yield f'{label}: {d[key]}\n'
            yield f'Fits: {"yes" if d.get("feasible") else "no"}\n'
        n,size=db.execute('SELECT COUNT(*),COALESCE(SUM(size),0) FROM exports').fetchone()
        yield f'\nRegistered exported files: {n:,}\nLogical bytes: {size:,}\n'
        yield '\nOriginal diagnostic reasons may remain in Russian; filenames and book metadata are not translated.\n'
    p=state/'Summary EN.txt';atomic_text(p,summary())
    atomic_text(state/'Summary EN.html',['<!doctype html><html lang="en"><meta charset="utf-8"><title>FB2 Sorter — project summary</title><pre>',html.escape(p.read_text(encoding='utf-8-sig')),'</pre></html>'])
    def history():
        yield 'Historical copies retained without deletion. A missing source is not proof of censorship.\nSource | Member | Exported path | Original event | Detected\n'
        for row in db.execute('SELECT b.source,b.member,e.path,h.event,h.detected FROM source_history h JOIN books b ON b.uid=h.uid JOIN exports e ON b.uid=e.uid ORDER BY b.source,b.member'):
            yield ' | '.join(str(x) for x in row)+'\n'
    atomic_text(state/'Historical books EN.txt',history())
