"""Compact run-specific report; legacy summary.json remains unchanged."""
import json, os, tempfile

def write_run_summary(engine, counts, candidates):
    from engine import RELEASE
    db=engine.db; state=engine.state
    n,size=db.execute('SELECT COUNT(*),COALESCE(SUM(size),0) FROM exports').fetchone()
    pending=db.execute('SELECT COUNT(*) FROM plan p LEFT JOIN exports e ON e.uid=p.uid WHERE e.uid IS NULL OR e.path<>p.path OR e.size<>p.size OR e.level<>p.level').fetchone()[0]
    result=dict(schema=1,release=RELEASE,run=engine.run_info,source=str(engine.src),destination=str(engine.dst),
        filters=dict(excluded=sorted(engine.excluded),russian_only=engine.russian_only,quality=engine.quality_profile,max_level=engine.max_level,output_format=engine.output_format,zip_level=engine.zip_level,limit=engine.limit,reserve=engine.reserve,review_languages=engine.review_languages,retry_errors=engine.retry_errors,series=sorted(engine.series)),
        counts=counts,registered_exports=n,registered_bytes=size,pending_in_database=pending,
        archive_errors=db.execute("SELECT COUNT(*) FROM sources WHERE error<>''").fetchone()[0],
        repaired_books=db.execute("SELECT COUNT(*) FROM books WHERE json_type(meta,'$._repair')='array'").fetchone()[0],
        alternatives=candidates,deferred_count=engine.deferred_count,deferred=engine.deferred,
        current_plan=engine.current_plan,current_verification=engine.current_verification,
        older_plan_available=engine.current_plan is None and (state/'plan.json').exists(),
        older_verification_available=engine.current_verification is None and (state/'verification.json').exists())
    fd,tmp=tempfile.mkstemp(prefix='.run-summary-',dir=state)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
        os.replace(tmp,state/'run_summary.json')
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def write_run_marker(engine):
    """Replace stale summary at operation start, under the project lock."""
    from engine import RELEASE
    state=engine.state
    result=dict(schema=1,release=RELEASE,run=engine.run_info,
        current_plan=None,current_verification=None,
        older_plan_available=(state/'plan.json').exists(),
        older_verification_available=(state/'verification.json').exists())
    fd,tmp=tempfile.mkstemp(prefix='.run-start-',dir=state)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
        os.replace(tmp,state/'run_summary.json')
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
