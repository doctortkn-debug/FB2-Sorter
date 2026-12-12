"""Explicitly lossy text export. Never a preservation conversion."""
import os, tempfile, zipfile, uuid, re, datetime
from pathlib import Path
from lxml import etree as ET
from reader41 import Book
from formats47 import EpubBook, PdfBook, sha
from additional48 import publish

WARNING='Только текст: иллюстрации, стили, сноски как ссылки, метаданные и структура могут быть утрачены. PDF: высокий риск нарушения порядка текста; OCR отсутствует. Оригинал сохраняется.'
def normalized(s):return ' '.join(s.split())
def convert_text(source,target,*,deterministic=False):
    source=Path(source).resolve();target=Path(target).absolute();ext=target.suffix.lower()
    if ext not in ('.fb2','.epub') or source.suffix.lower()==ext:raise ValueError('Выберите другой формат FB2 или EPUB')
    if target.exists() or target.is_symlink():raise FileExistsError(target)
    h=sha(source); title=source.stem
    if source.suffix.lower()=='.pdf':
        b=PdfBook(source)
        try:
            parts=[]; length=0
            for i in range(b.count):
                s=b.text(i)
                if not s.strip():raise ValueError(f'Страница {i+1} без текста; экспорт остановлен, OCR отсутствует')
                length+=len(s)
                if length>32*1024**2:raise ValueError('Лимит текста 32 млн символов')
                parts.append(s)
            text='\n\n'.join(parts)
        finally:b.close()
    elif source.suffix.lower()=='.epub':text=EpubBook(source).text
    else:text=Book(source).text
    lines=[s for s in text.splitlines() if s.strip()]; expected=normalized(text)
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.text-export-',dir=target.parent) as d:
        tmp=Path(d)/target.name
        if ext=='.fb2':
            ns='http://www.gribuser.ru/xml/fictionbook/2.0';root=ET.Element('{'+ns+'}FictionBook',nsmap={None:ns});sub=lambda p,n:ET.SubElement(p,'{'+ns+'}'+n)
            desc=sub(root,'description');ti=sub(desc,'title-info');sub(ti,'genre').text='other';a=sub(ti,'author');sub(a,'nickname').text='Не указан';sub(ti,'book-title').text=title;sub(ti,'lang').text='und';di=sub(desc,'document-info');a=sub(di,'author');sub(a,'nickname').text='FB2 Sorter';sub(di,'date').text='';sub(di,'id').text=str(uuid.uuid5(uuid.NAMESPACE_URL,h+ext)) if deterministic else str(uuid.uuid4());sub(di,'version').text='1.0';sec=sub(sub(root,'body'),'section')
            for line in lines:sub(sec,'p').text=line
            tmp.write_bytes(ET.tostring(root,encoding='UTF-8',xml_declaration=True)); actual=Book(tmp).text
        else:
            ns='http://www.w3.org/1999/xhtml';root=ET.Element('{'+ns+'}html',nsmap={None:ns});head=ET.SubElement(root,'{'+ns+'}head');ET.SubElement(head,'{'+ns+'}title').text=title;body=ET.SubElement(root,'{'+ns+'}body')
            # Split into documents to stay below reader's 16 MiB limit.
            chunks=[]; size=0
            for line in lines:
                n=len(line.encode('utf-8'))*5+20
                if size+n>2*1024**2 and len(body):chunks.append(ET.tostring(root,encoding='UTF-8',xml_declaration=True));body.clear();size=0
                if n>2*1024**2:raise ValueError('Слишком длинный абзац')
                ET.SubElement(body,'{'+ns+'}p').text=line;size+=n
            if len(body):chunks.append(ET.tostring(root,encoding='UTF-8',xml_declaration=True))
            import html
            ident=str(uuid.uuid5(uuid.NAMESPACE_URL,h+ext)) if deterministic else str(uuid.uuid4());modified='2000-01-01T00:00:00Z' if deterministic else datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ');manifest=''.join(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>' for i in range(len(chunks)));spine=''.join(f'<itemref idref="c{i}"/>' for i in range(len(chunks)))
            with zipfile.ZipFile(tmp,'x') as z:
                def write(name,data,compress_type=zipfile.ZIP_STORED):
                    z.writestr(zipfile.ZipInfo(name) if deterministic else name,data,compress_type=compress_type)
                write('mimetype','application/epub+zip',compress_type=zipfile.ZIP_STORED);write('META-INF/container.xml','<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>');write('book.opf',f'<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:uuid:{ident}</dc:identifier><dc:title>{html.escape(title)}</dc:title><dc:language>und</dc:language><meta property="dcterms:modified">{modified}</meta></metadata><manifest>{manifest}<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest><spine>{spine}</spine></package>');write('nav.xhtml','<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Оглавление</title></head><body><nav epub:type="toc"><ol>'+''.join(f'<li><a href="c{i}.xhtml">Раздел {i+1}</a></li>' for i in range(len(chunks)))+'</ol></nav></body></html>')
                for i,c in enumerate(chunks):write(f'c{i}.xhtml',c,compress_type=zipfile.ZIP_DEFLATED)
            actual=EpubBook(tmp).text
        if not expected or normalized(actual)!=expected:raise ValueError('Извлечённый текст не совпал')
        if sha(source)!=h:raise ValueError('Источник изменился')
        publish(tmp,target)
    return len(expected),WARNING
