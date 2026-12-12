"""Acceptance test for a locally supplied FB2; never redistributes the source."""
import sys,time,tempfile,hashlib
try:import resource
except ImportError:resource=None
from pathlib import Path
from reader41 import Book,ReaderStore
from conversion41 import convert

def run(p):
    p=Path(p);before=hashlib.sha256(p.read_bytes()).hexdigest();t=time.perf_counter();b=Book(p);elapsed=time.perf_counter()-t
    print(f'Исходный размер: {p.stat().st_size} байт; SHA-256: {before}')
    print(f'Разбор: {elapsed:.3f} с; текст: {len(b.text):,} символов; оглавление: {len(b.toc)} заголовков; фрагменты: {len(b.starts)}')
    assert ''.join(b.chunk(i) for i in range(len(b.starts)))==b.text
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);db=ReaderStore(d/'reader.sqlite3');o=b.starts[len(b.starts)//2];db.save('Основной',b.id,o);db.mark('Основной',b.id,o,b.text[o:o+20],'Test');db.close();db=ReaderStore(d/'reader.sqlite3');assert db.position('Основной',b.id)==o;assert db.marks('Основной',b.id)[0][1]==o;db.close()
        z=d/'test.fb2.zip';t=time.perf_counter();convert(p,z);print(f'ZIP: {z.stat().st_size} байт; {time.perf_counter()-t:.3f} с');r=d/'restored.fb2';convert(z,r);assert hashlib.sha256(r.read_bytes()).hexdigest()==before;assert Book(z).id==b.id
    assert hashlib.sha256(p.read_bytes()).hexdigest()==before
    print('PASS: все текстовые фрагменты, закладки/позиция SQLite, FB2→ZIP→FB2, исходник неизменён.')
    if resource:print(f'Пиковый RSS процесса Linux: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} МиБ (включает весь тест).')
if __name__=='__main__':run(sys.argv[1])
