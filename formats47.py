"""Read-only additional formats. No extraction to disk, no network or scripting."""
import bisect, hashlib, posixpath, zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from lxml import etree as ET


def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def xml(raw):
    r=ET.fromstring(raw,ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
    if r.getroottree().docinfo.doctype:raise ValueError('DTD не поддерживается')
    return r


def local(el):return ET.QName(el).localname if isinstance(el.tag,str) else ''


def member(base,href):
    u=urlsplit(href)
    if u.scheme or u.netloc:raise ValueError('Внешний ресурс не поддерживается')
    p=posixpath.normpath(posixpath.join(base,unquote(u.path)))
    if p.startswith(('../','/')) or p=='..' or '\\' in p:raise ValueError('Недопустимый путь EPUB')
    return p


class EpubBook:
    def __init__(self,path):
        self.id=sha(path);self.toc=[];self.metadata={};parts=[];pos=0
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            if len(names)!=len(set(names)):raise ValueError('Повторяющиеся пути EPUB')
            def read(n):
                if z.getinfo(n).file_size>16*1024**2:raise ValueError('Слишком большой раздел EPUB')
                return z.read(n)
            if read('mimetype')!=b'application/epub+zip':raise ValueError('Некорректный mimetype EPUB')
            container=xml(read('META-INF/container.xml'))
            opf=next(x.get('full-path') for x in container.iter() if local(x)=='rootfile')
            opf=member('',opf);root=xml(read(opf));base=posixpath.dirname(opf)
            for x in root.iter():
                if local(x) in ('title','creator','language','identifier') and x.text:self.metadata.setdefault(local(x),[]).append(x.text)
            manifest={x.get('id'):x.get('href') for x in root.iter() if local(x)=='item'}
            def add(s):
                nonlocal pos
                if s:
                    pos+=len(s)
                    if pos>32*1024**2:raise ValueError('Текст EPUB превышает лимит 32 млн символов')
                    parts.append(s)
            def walk(x):
                name=local(x)
                if name in ('script','style','head','svg','audio','video') or not name:return
                if name in ('h1','h2','h3','h4','h5','h6'):
                    title=' '.join(' '.join(x.itertext()).split())
                    if title:self.toc.append((int(name[1]),title,pos))
                add(x.text)
                for c in x:walk(c);add(c.tail)
                if name in ('p','div','li','br','section','h1','h2','h3','h4','h5','h6','tr'):add('\n\n')
            for x in root.iter():
                if local(x)!='itemref':continue
                href=manifest[x.get('idref')];doc=xml(read(member(base,href)))
                body=next((e for e in doc.iter() if local(e)=='body'),None)
                if body is None:raise ValueError('Нет body в разделе EPUB')
                walk(body);add('\n\n')
        self.text=''.join(parts)
        if not self.text.strip():raise ValueError('Нет читаемого текста EPUB')
        self.starts=[0];start=0
        while start+12000<len(self.text):
            end=self.text.rfind('\n',start+6000,start+12000);start=end+1 if end>=0 else start+12000;self.starts.append(start)
    def page(self,offset):return max(0,bisect.bisect_right(self.starts,max(0,min(offset,len(self.text)-1)))-1)
    def chunk(self,i):return self.text[self.starts[i]:self.starts[i+1] if i+1<len(self.starts) else len(self.text)]


class PdfBook:
    def __init__(self,path):
        try:import pypdfium2 as pdfium
        except ImportError:raise ValueError('Для PDF установите pypdfium2 из requirements.txt') from None
        self.path=Path(path);self.id=sha(path);self.doc=pdfium.PdfDocument(str(path));self.count=len(self.doc)
        if not self.count:self.close();raise ValueError('PDF не содержит страниц')
    def render(self,i,scale=1):
        page=self.doc[i]
        try:
            w,h=page.get_size();scale=min(float(scale),4000/max(w,h),(12000000/(w*h))**.5)
            bitmap=page.render(scale=scale)
            try:return bitmap.to_pil().copy()
            finally:bitmap.close()
        finally:page.close()
    def text(self,i):
        page=self.doc[i]
        try:
            t=page.get_textpage()
            try:return t.get_text_range()
            finally:t.close()
        finally:page.close()
    def contents(self):
        result=[]
        for bm in self.doc.get_toc():
            dest=bm.get_dest()
            if dest is not None:
                i=dest.get_index()
                if 0<=i<self.count:result.append((bm.level,bm.get_title(),i))
            if len(result)>=10000:break
        return result
    def search_page(self,i,query):
        import re
        text=self.text(i)
        return [(m.start(),text[max(0,m.start()-35):m.end()+55].replace('\r',' ').replace('\n',' ')) for m in __import__('itertools').islice(re.finditer(re.escape(query),text,re.IGNORECASE),500)] if query else []
    def close(self):self.doc.close()
