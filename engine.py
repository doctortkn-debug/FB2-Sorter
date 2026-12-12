"""FB2 Sorter 3.0 — local, resumable, conservative FB2 library builder."""
from __future__ import annotations
import os, re, io, json, csv, math, time, base64, hashlib, shutil, sqlite3, zipfile, unicodedata, threading, tempfile, contextlib, collections, sys, ctypes
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from concurrent.futures.process import BrokenProcessPool
import multiprocessing
import queue
from repairs import repair_fb2
from languages import classify_text, russian_metadata
from normalization import Normalizer
from bibliographic import universe_path
from zipraw import PackedFB2,read_payload,unpack_payload
from migration import backup_database
from error_export import error_candidates
try: import psutil
except ImportError: psutil=None
from PIL import Image, ImageOps
from lxml import etree as ET

VERSION='4.1.0'
RELEASE='4.1 RC2'
ERROR_REVIEW_VERSION='4.1-rc2-error1'
# Analysis algorithms are unchanged from 3.5; do not trigger a mass re-review.
REVIEW_VERSION='3.5.0'
GB=10**9
LIMIT=1000*GB
RESERVE=5*GB
LEVELS=((1600,85),(1400,80),(1200,75),(1000,70),(800,65))
EXCLUDED={
 'fanfiction':'Фанфики','comics':'Комиксы','manga':'Манга','graphic_novel':'Графические романы','graphic_novels':'Графические романы',
 'comic':'Комиксы','comic_book':'Комиксы','манга':'Манга','комиксы':'Комиксы','графические романы':'Графические романы','графический роман':'Графические романы','комикс':'Комиксы','graphic-novel':'Графические романы',
 'computer_translation':'Машинные переводы','unfinished':'Незаконченные произведения','llm_art':'ИИ-литература','periodic':'Периодические издания',
 'sf_litrpg':'ЛитРПГ','boyar_anime':'Бояръ-аниме','sf_realrpg':'РеалРПГ','computers':'Компьютеры','comp_db':'Базы данных',
 'comp_www':'Интернет','comp_hard':'Компьютерное оборудование','comp_osnet':'Операционные системы и сети','tbg_computers':'Учебники по компьютерам','dorama':'Дорама'}
ART_PREFIX=('sf','prose','det','love','adv','humor','child','poetry','dram','popadancy','network_literature')
PROTECTED_PREFIX=('sci','ref','relig','nonf','home','design','art','geo','mil','auto','econom','tbg','comp','bus','psy')
SERIES_DEFAULT=['Ересь Хоруса','Осада Терры','Примархи','Horus Heresy','The Horus Heresy','Siege of Terra','The Primarchs','S.T.A.L.K.E.R.','Сталкер','Метро 2033','Вселенная Метро 2033','Забытые королевства','Forgotten Realms','Warhammer 40000','Warhammer 40,000','Warhammer 40K','Warhammer Fantasy','Warhammer: Age of Sigmar','Warhammer: The Old World','Warhammer 40.000','Warhammer Fantasy Battles','Warhammer Horror','Проект S.T.A.L.K.E.R.','Вселенная «Метро 2033»','Я – сталкер','СТАЛКЕР: Новая зона']
RU=set('и в во не что он на я с со как это к ко но а то все всё она так его от за по из у же вы ты мы они был была были быть для до или если уже только еще ещё который которая когда где почему чтобы потому меня тебя себя мне тебе ему ей их о об обо этот эта эти того там здесь сейчас очень нет да есть можно нельзя мой твой свой которые потом ничего никто чем такой такая тоже даже между над под при после перед без'.split())
OTHER=[set(x.split()) for x in ('і та що це він вона вони його її їх як але чи для від до коли який яка які було бути немає цього тому щоб також лише вже ще дуже зараз тут мене тебе собі свій свої між над під після перед без','і ў што гэта ён яна яны яго яе іх як але ці для ад да калі які якая якія было быць няма гэтага таму каб таксама толькі ўжо яшчэ вельмі цяпер тут мяне цябе сабе свой свае','и в не че той тя те това тези този със към за от на по но или ако когато който която които беше бяха съм сме сте са няма има като така много още вече само също него нея тях','и је су сам смо сте није нису да се што који која које он она они њега њих њој један једна како али када сада овде зашто зато тако био била били бити')]
XL='{http://www.w3.org/1999/xlink}href'
class Stop(Exception): pass
class Blocked(Exception): pass
class LocalPreparationError(ValueError): pass

def sha(b): return hashlib.sha256(b).hexdigest()
def norm(s): return unicodedata.normalize('NFC',str(s or '')).strip()
def key(s): return norm(s).casefold()
def local(e): return ET.QName(e).localname if isinstance(e.tag,str) else ''
def kids(e,n): return [x for x in e if local(x)==n] if e is not None else []
def child(e,n): return next(iter(kids(e,n)),None)
def val(e,n):
    x=child(e,n); return norm(''.join(x.itertext())) if x is not None else ''
def parse(raw):
    p=ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,huge_tree=True,remove_blank_text=False,strip_cdata=False,collect_ids=False)
    t=ET.fromstring(raw,p)
    if local(t)!='FictionBook' or t.getroottree().docinfo.doctype or not kids(t,'body'): raise ValueError('Некорректный FB2 / DTD / нет body')
    return t

def body_text(t):
    parts=[]
    for b in kids(t,'body'):
        if key(b.get('name')) in ('notes','comments','footnotes'): continue
        for x in b.iter():
            if local(x) in ('p','v') and not any(local(a) in ('title','epigraph','annotation','cite') for a in x.iterancestors()): parts.append(''.join(x.itertext()))
    return '\n'.join(parts)
def classify(t,meta_lang=''):
    return classify_text(body_text(t),meta_lang)

def author(a):
    last=val(a,'last-name'); first=' '.join(filter(None,[val(a,'first-name'),val(a,'middle-name')]))
    return (last+(', '+first if first else '')) if last else (first or val(a,'nickname'))
def idx_author(s):
    a=[]
    for part in s.strip(':').split(':'):
        p=part.split(','); n=norm(p[0]); first=' '.join(x.strip() for x in p[1:] if x.strip()); a.append(n+(', '+first if first else '') if n else first)
    return [x for x in a if x]
def metadata(t,idx):
    d=child(t,'description'); ti=child(d,'title-info'); di=child(d,'document-info'); pi=child(d,'publish-info')
    authors=[author(a) for a in kids(ti,'author')]; authors=[a for a in authors if a] or idx_author(idx.get('authors',''))
    seq=child(ti,'sequence'); gs={key(''.join(x.itertext())) for x in kids(ti,'genre')} | set(idx.get('genres',[])); gs.discard('')
    translators=[author(a) for a in kids(ti,'translator')]; translators=[a for a in translators if a]
    covers={x.get(XL,'').lstrip('#') for c in kids(ti,'coverpage') for x in c.iter() if local(x)=='image'}
    return dict(author=authors[0] if authors else 'Неизвестный автор',authors=authors,title=val(ti,'book-title') or idx.get('title',''),series=(norm(seq.get('name')) if seq is not None else '') or idx.get('series',''),num=(norm(seq.get('number')) if seq is not None else '') or idx.get('num',''),genres=sorted(gs),lang=val(ti,'lang') or idx.get('lang',''),translators=translators,year=val(pi,'year'),publisher=val(pi,'publisher'),version=val(di,'version'),covers=sorted(covers),id=idx.get('id',''))

def tree_fingerprint(t):
    """Strict verification of all XML content except binary payload/type."""
    h=hashlib.sha256()
    def walk(e):
        tag=str(e.tag); binary=local(e)=='binary'; attrs=sorted((k,v) for k,v in e.attrib.items() if not(binary and k=='content-type'))
        for s in (tag,json.dumps(attrs,ensure_ascii=False),'' if binary else (e.text or ''),e.tail or ''): h.update(s.encode('utf-8'));h.update(b'\0')
        for x in e:walk(x)
        h.update(b'\xff')
    walk(t);return h.hexdigest()
def content_fingerprint(t,m,relaxed=False):
    # Conservative: preserve structure, notes, inline markup, translator differences and non-cover images.
    h=hashlib.sha256(); images={}
    for b in kids(t,'binary'):
        try: images[b.get('id','')]=sha(base64.b64decode(''.join((b.text or '').split()),validate=True))
        except Exception: return ''
    def put(s):h.update(str(s).encode('utf-8'));h.update(b'\0')
    def layout_text(s,container):
        if relaxed and container in ('body','section','title','poem','stanza','table','tr','cite','epigraph','annotation') and not (s or '').strip():return ''
        return re.sub(r'\s+',' ',s or '')
    def walk(e):
        put(str(e.tag)); attrs=[]
        for k,v in sorted(e.attrib.items()):
            if k==XL and local(e)=='image': v=images.get(v.lstrip('#'),v)
            attrs.append((k,v))
        put(json.dumps(attrs,ensure_ascii=False));put(layout_text(e.text,local(e)))
        for x in e:walk(x)
        put(layout_text(e.tail,local(e.getparent()) if e.getparent() is not None else ''));put('END')
    for b in kids(t,'body'):walk(b)
    # Include non-cover binaries, including unreferenced images. Different content is preserved.
    # Cover reused inside body is already represented by image references above.
    for dig in sorted(v for k,v in images.items() if k not in m['covers']):put(dig)
    put(json.dumps(sorted(key(x) for x in m['translators']),ensure_ascii=False));return h.hexdigest()

def image_ok_for_art(im, m):
    gs=m['genres']
    if not gs or any(g.startswith(PROTECTED_PREFIX) for g in gs) or not any(g.startswith(ART_PREFIX) for g in gs):return False
    if getattr(im,'is_animated',False) or im.mode not in ('RGB','L','CMYK','P') or 'transparency' in im.info:return False
    if im.width<400 or im.height<400 or im.width*im.height>64_000_000:return False
    # Conservative heuristic: protect small palettes, diagrams, very high contrast and line art.
    thumb=im.convert('RGB'); thumb.thumbnail((256,256)); colors=thumb.getcolors(4096)
    if colors is not None and len(colors)<300:return False
    gray=thumb.convert('L'); hist=gray.histogram(); total=sum(hist)
    if (sum(hist[:25])+sum(hist[230:]))/max(1,total)>.72:return False
    if gray.entropy()<4.2:return False
    return True

_IMAGE_CACHE=collections.OrderedDict()
_IMAGE_CACHE_BYTES=0
_IMAGE_CACHE_LIMIT=32*1024**2

def _cache_put(k,encoded):
    global _IMAGE_CACHE_BYTES
    n=sum(len(v) for v in encoded.values())
    if n>_IMAGE_CACHE_LIMIT:return
    if k in _IMAGE_CACHE:_IMAGE_CACHE_BYTES-=sum(len(v) for v in _IMAGE_CACHE.pop(k).values())
    _IMAGE_CACHE[k]=encoded;_IMAGE_CACHE_BYTES+=n
    while _IMAGE_CACHE_BYTES>_IMAGE_CACHE_LIMIT or len(_IMAGE_CACHE)>4096:
        _,v=_IMAGE_CACHE.popitem(last=False);_IMAGE_CACHE_BYTES-=sum(len(x) for x in v.values())

def image_variants(raw,m,need_level=None):
    """Exact serialized candidate sizes, with a bounded per-process JPEG cache.
    The actual encoder settings are identical to v3.2 for compatibility with cached sizes.
    """
    t=parse(raw); original_fp=tree_fingerprint(t); binaries=kids(t,'binary');items=[]
    eligible=bool(m['genres']) and not any(g.startswith(PROTECTED_PREFIX) for g in m['genres']) and any(g.startswith(ART_PREFIX) for g in m['genres'])
    for b in binaries:
        text=b.text or '';typ=b.get('content-type','')
        try:
            if not eligible or not typ.lower().startswith('image/'):continue
            data=base64.b64decode(''.join(text.split()),validate=True);digest=hashlib.sha256(data).digest();k=(digest,need_level)
            full=(digest,None)
            if full in _IMAGE_CACHE:
                _IMAGE_CACHE.move_to_end(full);encoded_variants=_IMAGE_CACHE[full]
            elif k in _IMAGE_CACHE:
                _IMAGE_CACHE.move_to_end(k);encoded_variants=_IMAGE_CACHE[k]
            else:
                encoded_variants={}
                with Image.open(io.BytesIO(data)) as im:
                    if im.format in ('JPEG','PNG','BMP','TIFF','GIF','WEBP') and image_ok_for_art(im,m):
                        im.load();pix=ImageOps.exif_transpose(im).convert('L')
                        for level,(dim,quality) in enumerate(LEVELS,1):
                            if need_level is not None and level!=need_level:continue
                            cp=pix.copy();cp.thumbnail((dim,dim),Image.Resampling.LANCZOS)
                            buf=io.BytesIO();cp.save(buf,format='JPEG',quality=quality,optimize=True,progressive=False)
                            encoded_variants[level]=base64.b64encode(buf.getvalue()).decode('ascii')
                _cache_put(k,encoded_variants)
            variants={level:encoded for level,encoded in encoded_variants.items() if (need_level is None or level==need_level) and len(encoded)+len('image/jpeg') < len(text.encode('utf-8'))+len(typ.encode('utf-8'))}
            if variants:items.append((b,text,typ,variants))
        except (OSError,ValueError,Image.DecompressionBombError,OverflowError):continue
    def generate(level):
        changed=0
        for b,old,typ,variants in items:
            if level in variants:b.text=variants[level];b.set('content-type','image/jpeg');changed+=1
            else:b.text=old;b.set('content-type',typ)
        if not changed:return raw,0
        out=ET.tostring(t,encoding='UTF-8',xml_declaration=True,pretty_print=False)
        if len(out)>=len(raw):return raw,0
        check=parse(out)
        if tree_fingerprint(check)!=original_fp:raise ValueError('Изменилось содержимое XML')
        return out,changed
    if need_level is not None:return generate(need_level)
    sizes=[len(raw)]; counts=[0]
    for level in range(1,len(LEVELS)+1):
        out,c=generate(level);sizes.append(len(out));counts.append(c)
    return sizes,counts

def validate_binaries(t):
    ids=set()
    for b in kids(t,'binary'):
        ident=b.get('id','')
        if not ident or ident in ids:raise ValueError('Некорректный ID встроенного файла')
        ids.add(ident)
        base64.b64decode(''.join((b.text or '').split()),validate=True)
    for e in t.iter():
        if local(e)=='image':
            href=e.get(XL,'')
            if href.startswith('#') and href[1:] not in ids:raise ValueError('Отсутствует встроенное изображение '+href)

def excluded_reasons(m,excluded):
    bad=sorted(set(m.get('genres',[]))&excluded.keys())
    if not m.get('genres') and '__no_genre__' in excluded:bad.append('__no_genre__')
    if 'fanfiction' in excluded and re.search(r'(?:\bfan[- ]?fiction\b|\bфанфик(?:и|ов)?\b)',m.get('series',''),re.I):bad.append('fanfiction')
    return '; '.join(sorted({excluded[x] for x in bad}))

def analyze_one(raw,idx,excluded=None,russian_only=True):
    excluded=EXCLUDED if excluded is None else excluded
    digest=sha(raw);prepared=raw;events=[]
    try:t=parse(raw)
    except (ET.XMLSyntaxError,ValueError):
        prepared,events=repair_fb2(raw);t=parse(prepared)
    m=metadata(t,idx);bad=excluded_reasons(m,excluded)
    if bad:return dict(status='genre',reason=bad,meta=m,rawsha=digest,size=len(raw))
    lang=classify(t,m.get('lang',''))
    if russian_only and lang=='foreign':return dict(status='foreign',reason='Язык текста не русский',meta=m,rawsha=digest,size=len(raw))
    if not events:
        prepared,events=repair_fb2(raw,t)
        if events:t=parse(prepared);m=metadata(t,idx)
    validate_binaries(t)
    if events and not any(''.join(b.itertext()).strip() for b in kids(t,'body')):raise ValueError('После исправления в книге отсутствует текст')
    if events:
        m['_repair']=events;m['_prepared_sha']=sha(prepared)
    fingerprint=content_fingerprint(t,m) if len(body_text(t).strip())>=80 else ''
    if fingerprint and not events:m['_textsha_v33']=content_fingerprint(t,m,relaxed=True)
    quality=len(kids(t,'binary'))
    if not quality or not m['genres'] or any(g.startswith(PROTECTED_PREFIX) for g in m['genres']) or not any(g.startswith(ART_PREFIX) for g in m['genres']):
        sizes,counts=[len(prepared)]*(len(LEVELS)+1),[0]*(len(LEVELS)+1)
    else:sizes,counts=image_variants(prepared,m)
    return dict(status='keep',reason='Неопределённый язык' if lang=='unknown' else '',meta=m,rawsha=digest,textsha=fingerprint,size=len(raw),sizes=sizes,counts=counts,quality=quality)

def analyze_worker(raw,idx,excluded,prior=None,review_kind='',russian_only=True):
    original_size=raw.size if isinstance(raw,PackedFB2) else len(raw)
    try:
        raw=unpack_payload(raw)
        if prior and prior.get('rawsha') and sha(raw)!=prior['rawsha']:
            return {'fatal':'Исходный FB2 не совпадает с ранее сохранённой контрольной суммой'}
        if russian_only and review_kind=='language' and prior and prior['status'] in ('keep','foreign'):
            m=json.loads(prior['meta']);prepared=raw
            if m.get('_prepared_sha'):
                prepared,_=repair_fb2(raw)
                if sha(prepared)!=m['_prepared_sha']:raise ValueError('Результат прежнего восстановления изменился; требуется ручная проверка')
            t=parse(prepared);lang=classify(t,m.get('lang',''))
            if prior['status']=='keep' or lang=='foreign':
                r=dict(prior);r['meta']=m;r['sizes']=json.loads(r['sizes']);r['counts']=json.loads(r['counts'])
                r['status']='foreign' if lang=='foreign' else 'keep';r['reason']='Язык текста не русский' if lang=='foreign' else 'Неопределённый язык' if lang=='unknown' else ''
                if r['status']=='keep' and r.get('textsha') and not m.get('_repair'):m['_textsha_v33']=content_fingerprint(t,m,relaxed=True)
                return r
            # A previously excluded book that may actually be Russian needs full analysis.
        return analyze_one(raw,idx,excluded,russian_only)
    except Exception as e:
        reason=type(e).__name__+': '+str(e)
        if russian_only and review_kind=='language' and prior and prior['status'] in ('keep','foreign'):
            return {'review_warning':reason}
        return dict(status='error',reason=reason,size=original_size,rawsha=sha(raw) if isinstance(raw,bytes) else '')

def prepare_export(raw,m,rawsha,level,expected):
    if sha(raw)!=rawsha:raise ValueError('Исходный FB2 изменился после анализа')
    try:
        if m.get('_prepared_sha'):
            raw,events=repair_fb2(raw)
            if sha(raw)!=m['_prepared_sha']:raise LocalPreparationError('Восстановление не совпадает с планом; требуется повторная проверка книги')
        out,count=image_variants(raw,m,level) if level else (raw,0)
        if len(out)!=expected:raise LocalPreparationError('Размер оптимизированного файла отличается от плана; повторный анализ необходим')
        check=parse(out)
        if level or m.get('_prepared_sha'):validate_binaries(check)
    except LocalPreparationError:raise
    except (ValueError,ET.XMLSyntaxError) as exc:
        raise LocalPreparationError('Не удалось безопасно подготовить FB2: '+str(exc)) from exc
    return out,sha(out)

def zip_book(raw, compression):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=compression) as z:
        info=zipfile.ZipInfo('book.fb2',date_time=(1980,1,1,0,0,0))
        z.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED,compresslevel=compression)
    out=b.getvalue()
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        if z.read('book.fb2')!=raw:raise ValueError('ZIP: проверка распакованного содержимого не пройдена')
    return out

def prepare_worker(raw,m,rawsha,level,expected,compression=None,payload_size=None):
    try:
        out,digest=prepare_export(unpack_payload(raw),m,rawsha,level,expected if compression is None else payload_size)
        if compression is not None:
            out=zip_book(out,compression);digest=sha(out)
            if len(out)!=expected:raise LocalPreparationError('Размер ZIP отличается от плана; повторите анализ')
        return {'result':(out,digest)}
    except Exception as e:return {'error':type(e).__name__+': '+str(e),'local_retry':isinstance(e,LocalPreparationError)}

def safe_relative(path):
    from pathlib import PureWindowsPath
    p=Path(path);w=PureWindowsPath(path)
    if p.is_absolute() or p.anchor or w.is_absolute() or w.drive or w.root or '..' in p.parts or '..' in w.parts or not p.parts:raise Blocked('Небезопасный путь в рабочей базе: '+str(path))
    return p

def u16(s):return len(s.encode('utf-16-le'))//2
def fit(s,n=60,b=240):return u16(s)<=n and len(s.encode('utf-8'))<=b
def clean(s,fallback='Без названия'):
    s=norm(s);s=''.join(c for c in s if unicodedata.category(c) not in ('Cc','Cf','Cs'))
    s=re.sub(r'[<>:"/\\|?*]','-',s);s=re.sub(r'\s+',' ',s).strip(' .') or fallback
    if re.match(r'^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)',s,re.I):s='_'+s
    return s
def shorten(s,n,b=240,suffix=''):
    if fit(s+suffix,n,b):return s+suffix
    cut=s
    while cut and not fit(cut+'…'+suffix,n,b):cut=cut[:-1]
    if not cut:return suffix.strip() or '_'
    if ' ' in cut and len(cut.rsplit(' ',1)[0])>=len(cut)*.7:cut=cut.rsplit(' ',1)[0]
    return cut.rstrip(' .')+'…'+suffix
def folder_name(s,n=60):
    cleaned=clean(s);suffix=' ['+sha(norm(s).encode())[:8]+']' if cleaned!=norm(s) or not fit(cleaned,n) else ''
    return shorten(cleaned,n,suffix=suffix)
def series_number(n):
    n=norm(n).replace(',','.');match=re.fullmatch(r'(\d+)(?:\.(\d+))?',n)
    if match:
        a,b=match.groups();return a.zfill(4)+(('.'+b) if b else '')+' - '
    return shorten(clean(n),12)+' - ' if n else ''
def cross_series(s,series_set):
    k=key(s);aliases={'warhammer 40000: ересь хоруса':'Ересь Хоруса','warhammer 40000: horus heresy':'Ересь Хоруса','warhammer 40000: ересь гора':'Ересь Хоруса','horus heresy':'Ересь Хоруса','the horus heresy':'Ересь Хоруса','siege of terra':'Осада Терры','the primarchs':'Примархи','ересь хоруса: примархи':'Примархи','вселенная «метро 2033»':'Вселенная Метро 2033','warhammer 40.000':'Warhammer 40000','warhammer 40,000':'Warhammer 40000','warhammer 40k':'Warhammer 40000'}
    if k in aliases:return aliases[k]
    if k in series_set or any(k.startswith(x) for x in ('warhammer 40000:','warhammer 40000 :','warhammer fantasy:','ересь хоруса:','забытые королевства:','forgotten realms:','метро 2033:','s.t.a.l.k.e.r.:')):return s
    return ''
def make_path(m,uid,dst,series_set,used,folder_hint=None,extension=".fb2"):
    a=m['author'];s=m['series'];title=clean(m['title'],'Без названия');prefix=series_number(m['num']) if s else ''
    first=a[:1].upper().replace('Ё','Е');letter=first if 'А'<=first<='Я' else 'A-Z' if 'A'<=first<='Z' else '0-9' if first.isdigit() else 'Прочее'
    if a=='Неизвестный автор':parts=['Неизвестный автор',folder_name(s or 'Вне серий')]
    elif universe_path(s):parts=['Межавторские серии']+[folder_name(x) for x in universe_path(s)];title=clean(a+' - '+title)
    elif cross_series(s,series_set):parts=['Межавторские серии',folder_name(cross_series(s,series_set))];title=clean(a+' - '+title)
    else:parts=[letter,folder_name(a)]+([] if not s and m.get('_flat') else [folder_name(s or 'Вне серий')])
    def candidate(parts,suffix):
        parent=Path(*parts); budget=min(120,200-u16(str(parent))-1,240-u16(str(dst/parent))-1)
        if budget<40:return None
        if not fit(prefix+title+suffix+extension,budget) and not suffix:suffix=' ['+clean(m.get('id') or uid[:12])+']'
        name=shorten(prefix+title,budget,suffix=suffix+extension)
        p=str(parent/name)
        if u16(p)>200 or u16(str(dst/p))>240 or not fit(name,120):return None
        return p
    suffix=''
    if not m['title']:suffix=' ['+uid[:12]+']'
    candidates=([list(folder_hint)] if folder_hint else [])+[parts,[folder_name(x,36) for x in parts],['Резерв']]
    for folders in candidates:
        p=candidate(folders,suffix)
        if p and key(p) not in used:used.add(key(p));return p
        detail=', '.join(filter(None,[('перевод '+', '.join(m.get('translators',[]))) if m.get('translators') else '',m.get('year',''),m.get('publisher',''),('версия '+m['version']) if m.get('version') else '']))
        if detail:
            p=candidate(folders,' ('+shorten(clean(detail),35)+')')
            if p and key(p) not in used:used.add(key(p));return p
        p=candidate(folders,' ['+uid[:16]+']')
        if p and key(p) not in used:used.add(key(p));return p
    p=str(Path('Резерв')/(uid+extension))
    if u16(str(dst/p))>240 or key(p) in used:raise Blocked('Путь назначения слишком длинный либо конфликтует: '+str(dst))
    used.add(key(p));return p

def cluster_size(path):
    if os.name=='nt':
        root=Path(path).anchor; a=ctypes.c_ulong();b=ctypes.c_ulong();c=ctypes.c_ulong();d=ctypes.c_ulong()
        if ctypes.windll.kernel32.GetDiskFreeSpaceW(root,ctypes.byref(a),ctypes.byref(b),ctypes.byref(c),ctypes.byref(d)):return a.value*b.value
        raise Blocked('Не удалось определить размер кластера')
    return os.statvfs(path).f_frsize

def volume_identity(path):
    p=nearest(Path(path).resolve())
    if os.name=='nt':
        serial=ctypes.c_ulong();length=ctypes.c_ulong();flags=ctypes.c_ulong()
        if not ctypes.windll.kernel32.GetVolumeInformationW(str(p.anchor),None,0,ctypes.byref(serial),ctypes.byref(length),ctypes.byref(flags),None,0):raise Blocked('Не удалось определить ID тома назначения')
        return f'{serial.value:08X}'
    return str(p.stat().st_dev)

def nearest(p):
    while not p.exists():
        if p.parent==p:raise Blocked("Накопитель недоступен: "+str(p))
        p=p.parent
    return p

def alloc(n,c):return ((n+c-1)//c)*c

def dir_overhead(paths,c):
    # Conservative exFAT directory accounting: file/stream/name entries + cluster rounding per directory.
    counts=collections.Counter(); seen=set()
    for path in paths:
        p=Path(path);counts[str(p.parent)]+=32*(3+math.ceil(u16(p.name)/15))
        for d in [p.parent,*p.parent.parents]:
            if str(d)=='.' or str(d) in seen:continue
            seen.add(str(d));counts[str(d.parent)]+=32*(3+math.ceil(u16(d.name)/15));counts[str(d)]+=128
    return sum(alloc(n+128,c) for n in counts.values())

def discover(src):
    def fail(e):raise Blocked("Ошибка обхода источника: "+str(e))
    for root,dirs,files in os.walk(src,followlinks=False,onerror=fail):
        dirs[:]=sorted(d for d in dirs if not Path(root,d).is_symlink())
        for f in sorted(files):
            p=Path(root,f)
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.zip','.fb2'):yield p

def stamp(p):
    s=p.stat();return f'{s.st_size}:{s.st_mtime_ns}'

def database(path):
    db=sqlite3.connect(path)
    try:
        db.row_factory=sqlite3.Row;db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=FULL');db.executescript('''
    CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT);
    CREATE TABLE IF NOT EXISTS idx(archive TEXT, member TEXT, data TEXT, PRIMARY KEY(archive,member));
    CREATE TABLE IF NOT EXISTS sources(path TEXT PRIMARY KEY,stamp TEXT,complete INTEGER DEFAULT 0,error TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS books(uid TEXT PRIMARY KEY,source TEXT,member TEXT,ordinal INTEGER,stamp TEXT,status TEXT,reason TEXT,meta TEXT,rawsha TEXT,textsha TEXT,size INTEGER,sizes TEXT,counts TEXT,quality INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS books_source ON books(source);
    CREATE TABLE IF NOT EXISTS exports(uid TEXT PRIMARY KEY,path TEXT UNIQUE,level INTEGER,size INTEGER,digest TEXT,rawsha TEXT);
    CREATE TABLE IF NOT EXISTS plan(uid TEXT PRIMARY KEY,path TEXT UNIQUE,level INTEGER,size INTEGER);
    CREATE TABLE IF NOT EXISTS source_history(uid TEXT PRIMARY KEY, prior_status TEXT, prior_reason TEXT, event TEXT, detected TEXT);
    CREATE TABLE IF NOT EXISTS reviewed(uid TEXT PRIMARY KEY,version TEXT,kind TEXT);
    CREATE TABLE IF NOT EXISTS review_warnings(uid TEXT PRIMARY KEY,source TEXT,member TEXT,reason TEXT);
    CREATE TABLE IF NOT EXISTS filter_previous(uid TEXT PRIMARY KEY,status TEXT,reason TEXT);
    ''');return db
    except BaseException:
        db.close();raise

def getcfg(db,k):
    r=db.execute('SELECT v FROM config WHERE k=?',(k,)).fetchone();return r[0] if r else None
def setcfg(db,k,v):db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(k,v))

def read_index(db,index,stop,notify,pause=None):
    if not index:return
    signature=str(index.resolve())+':'+stamp(index)
    if getcfg(db,'index')==signature:return
    old=getcfg(db,'index')
    if old and old.rsplit(':',2)[-2:]==signature.rsplit(':',2)[-2:] and db.execute('SELECT 1 FROM idx LIMIT 1').fetchone():
        setcfg(db,'index',signature);db.commit();return
    db.execute('DROP TABLE IF EXISTS temp.idx_new');db.execute('CREATE TEMP TABLE idx_new(archive TEXT,member TEXT,data TEXT,PRIMARY KEY(archive,member))');n=0
    try:
        with zipfile.ZipFile(index) as z:
            for name in z.namelist():
                if not name.lower().endswith('.inp'):continue
                batch=[];archive=Path(name).stem.casefold()+'.zip'
                with z.open(name) as f:
                    for raw in f:
                        if stop.is_set():raise Stop()
                        while pause is not None and pause.is_set():
                            if stop.wait(.2):raise Stop()
                        p=raw.decode('utf-8-sig','replace').rstrip('\r\n').split('\x04')
                        if len(p)<12:continue
                        m=dict(authors=p[0],genres=[key(g) for g in p[1].split(':') if g],title=p[2],series=p[3],num=p[4],id=p[7],lang=p[11])
                        member=Path(p[5]).stem.casefold();batch.append((archive,member,json.dumps(m,ensure_ascii=False)));n+=1
                        if len(batch)>=4000:db.executemany('INSERT OR REPLACE INTO idx_new VALUES(?,?,?)',batch);batch=[]
                    db.executemany('INSERT OR REPLACE INTO idx_new VALUES(?,?,?)',batch)
                notify('Индекс INPX',n,0,name)
        if not n:raise Blocked('В новом INPX нет записей; прежний индекс сохранён.')
        if str(index.resolve())+':'+stamp(index)!=signature:raise Blocked('INPX изменился во время чтения; прежний индекс сохранён.')
        if stop.is_set():raise Stop()
        db.create_function('archive_key',1,lambda v:Path(v).name.casefold(),deterministic=True)
        db.create_function('member_key',1,lambda v:Path(v).stem.casefold(),deterministic=True)
        db.execute('DROP TABLE IF EXISTS temp.idx_changed')
        db.execute('CREATE TEMP TABLE idx_changed(uid TEXT PRIMARY KEY)')
        db.execute("""INSERT INTO idx_changed SELECT b.uid FROM books b
            LEFT JOIN idx o ON o.archive=archive_key(b.source) AND o.member=member_key(b.member)
            LEFT JOIN idx_new n ON n.archive=archive_key(b.source) AND n.member=member_key(b.member)
            WHERE o.data IS NOT n.data AND NOT EXISTS(SELECT 1 FROM exports e WHERE e.uid=b.uid)""")
        db.execute("UPDATE books SET status='retry',reason='Изменены метаданные INPX' WHERE uid IN (SELECT uid FROM idx_changed)")
        db.execute('DELETE FROM reviewed WHERE uid IN (SELECT uid FROM idx_changed)')
        db.execute('DELETE FROM filter_previous WHERE uid IN (SELECT uid FROM idx_changed)')
        db.execute('DELETE FROM idx');db.execute('INSERT INTO idx SELECT * FROM idx_new');setcfg(db,'index',signature)
        db.execute('DROP TABLE idx_changed');db.execute('DROP TABLE idx_new');db.commit()
    except BaseException:
        db.rollback();raise

def md5_manifest(src):
    out={}
    for p in src.rglob('*.md5'):
        try:
            for line in p.read_text(encoding='utf-8-sig',errors='replace').splitlines():
                m=re.match(r'^([0-9a-fA-F]{32})\s+\*?(.+)$',line)
                if m:out[Path(m[2]).name.casefold()]=m[1].lower()
        except OSError:pass
    return out

def hash_file(p,algorithm='sha256',stop=None):
    h=hashlib.new(algorithm)
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(4*1024*1024),b''):
            if stop is not None and stop.is_set():raise Stop()
            h.update(chunk)
    return h.hexdigest()

class Engine:
    def __init__(self,src,dst,state,index=None,workers=14,limit=LIMIT,reserve=RESERVE,notify=lambda *x:None,stop=None,pause=None,series=None,excluded=None,metrics=lambda x:None,analysis_cluster=4096,quality_profile="auto",max_level=5,buffer_gib=8,retry_errors=False,review_languages=True,analysis_mode=False,russian_only=False,output_format="fb2",zip_level=6,buffer_mib=None,write_batch=1,ui_language="ru"):
        if output_format not in ('fb2','fb2.zip') or zip_level not in (1,6,9):raise ValueError('Недопустимый формат или уровень ZIP')
        self.run_info=None;self.current_plan=None;self.current_verification=None;self.deferred=[];self.deferred_count=0
        self.ui_language=ui_language if ui_language in ("ru","en") else "ru";self.output_format=output_format;self.zip_level=zip_level
        self.write_batch=int(write_batch)
        if self.write_batch not in (1,16,64):raise ValueError("Недопустимый размер пакета записи")
        self.src=Path(src).resolve();self.dst=Path(dst).resolve();self.state=Path(state).resolve();self.index=Path(index).resolve() if index else None
        self.workers=max(1,min(61,int(workers)));self.limit=int(limit);self.reserve=int(reserve);self.notify=notify;self.stop=stop or threading.Event();self.pause=pause or threading.Event();self.series={key(s) for s in (series if series is not None else SERIES_DEFAULT)};self.db=None;self.excluded=dict({} if excluded is None else excluded);self.metrics=metrics;self.last_metrics=0;self.scan_total=0;self.scan_done=0;self.read_bytes=0;self.written_bytes=0;self.volume_id=None if analysis_mode else volume_identity(self.dst);self.volume_last=0;self.queue_bytes=0;self.queue_count=0;self.queue_cap=max(32,min(32768,int(buffer_mib if buffer_mib is not None else float(buffer_gib)*1024)))*1024**2;self.memory_pressure=False;self.resource_check=0;self.scan_stats=None;self.stats_time=0;self.new_done=0;self.last_error_detail=''
        self.buffer_max=max(32,min(32768,int(buffer_mib if buffer_mib is not None else float(buffer_gib)*1024)))*1024**2;self.analysis_cluster=int(analysis_cluster);self.quality_profile=quality_profile;self.max_level=max(0,min(5,int(max_level)));self.retry_errors=retry_errors;self.review_languages=review_languages;self.russian_only=bool(russian_only);self.analysis_mode=analysis_mode
        if self.analysis_cluster not in (4096,8192,16384,32768,65536,131072):raise ValueError('Недопустимый размер кластера плана')
        if quality_profile not in ('auto','original','high','compact','custom'):raise ValueError('Недопустимый профиль изображений')
        self.perf={'read_s':0.,'hash_s':0.,'queue_wait_s':0.,'commit_s':0.,'writer_s':0.,'idle_s':0.};self.reader_phase='';self.input_count=0;self.telemetry_time=0;self.pending_count=0;self.plan_cluster=self.analysis_cluster
        if not self.src.is_dir():raise Blocked('Исходная папка не существует')
        if self.src==self.dst or self.src in self.dst.parents or self.dst in self.src.parents:raise Blocked('Исходная и конечная папки не должны пересекаться')
        if self.dst in self.state.parents or self.state==self.dst or self.src in self.state.parents or self.state==self.src:raise Blocked('Рабочая база должна находиться вне папок книг')
    def check_volume(self,force=False):
        if self.analysis_mode:return
        now=time.monotonic()
        if force or now-self.volume_last>=1:
            if volume_identity(self.dst)!=self.volume_id:raise Blocked('Том назначения изменился. Запись остановлена.')
            self.volume_last=now
    def tick(self):
        if self.stop.is_set():raise Stop()
        self.check_volume()
        while self.pause.is_set():
            if self.stop.wait(.2):raise Stop()
    def say(self,stage,n=0,total=0,msg=''):self.notify(stage,n,total,msg)
    def resource_budget(self):
        # Soft memory control: bound serialized work in flight, leave at least 8 GB
        # where possible (or a quarter of RAM on smaller systems).
        now=time.monotonic()
        if psutil and now-self.resource_check>=.5:
            self.resource_check=now
            vm=psutil.virtual_memory();reserve=min(8*1024**3,vm.total//4)
            self.queue_cap=max(32*1024**2,min(self.buffer_max,max(0,vm.available-reserve)//2))
            self.memory_pressure=vm.available<reserve
        return self.queue_cap
    def emit_metrics(self,force=False):
        now=time.monotonic()
        if not force and now-self.last_metrics<3:return
        self.last_metrics=now
        if force or self.scan_stats is None or now-self.stats_time>=20:
            self.scan_stats=self.db.execute('SELECT status,COUNT(*),COALESCE(SUM(size),0) FROM books GROUP BY status').fetchall();self.stats_time=now
        rows=self.scan_stats
        data={r[0]:[r[1],r[2]] for r in rows}
        data.update(scan_total=self.scan_total,scan_done=self.scan_done,read_bytes=self.read_bytes,written_bytes=self.written_bytes,queue_bytes=self.queue_bytes,queue_count=self.queue_count,queue_cap=self.queue_cap,memory_pressure=self.memory_pressure,new_done=self.new_done,last_error=self.last_error_detail)
        c=self.plan_cluster;n,sz,allocated=self.db.execute('SELECT COUNT(*),COALESCE(SUM(size),0),COALESCE(SUM(((size+?-1)/?)*?),0) FROM exports',(c,c,c)).fetchone();data.update(exported=n,exported_bytes=sz,exported_allocated=allocated,exported_cluster=c,archive_errors=self.db.execute("SELECT COUNT(*) FROM sources WHERE error<>''").fetchone()[0])
        data.update(workers=self.workers,reader_phase=self.reader_phase,input_count=self.input_count,pending_count=self.pending_count,perf=dict(self.perf))
        self.metrics(data)
        if force or now-self.telemetry_time>=5:
            self.telemetry_time=now;file=self.state/'performance.csv';fresh=not file.exists()
            with file.open('a',encoding='utf-8-sig',newline='') as f:
                w=csv.writer(f,delimiter=';')
                if fresh:w.writerow(['Время','Этап чтения','Новые книги','Буфер Б','Очередь чтения','Задач в пуле','CPU системы %','RAM доступно Б',*self.perf.keys()])
                w.writerow([time.strftime('%Y-%m-%d %H:%M:%S'),self.reader_phase,self.new_done,self.queue_bytes,self.input_count,self.pending_count,psutil.cpu_percent() if psutil else '',psutil.virtual_memory().available if psutil else '',*map(lambda n:round(n,3),self.perf.values())])
    def open(self,mode="create"):
        self.state.mkdir(parents=True,exist_ok=True);dbpath=self.state/'state.sqlite3'
        # A direct CLI migration is also safe even without the GUI import step.
        if dbpath.exists():
            with contextlib.closing(sqlite3.connect(dbpath)) as probe:
                version=getcfg(probe,'version')
            if version not in (None,'3.0.0','3.1.0','3.2.0','3.3.0','3.4.0','3.5.0','4.0.0',VERSION):raise Blocked('Несовместимая версия базы')
            origin={}
            if (self.state/'import_origin.json').exists():
                try:origin=json.loads((self.state/'import_origin.json').read_text(encoding='utf-8'))
                except (OSError,ValueError):pass
            if version and version!=VERSION and origin.get('version')!=version:
                backup=self.state/('backup-'+version+'.sqlite3')
                if not backup.exists():
                    self.say('Резервное копирование',0,0,'Снимок прежней рабочей базы')
                    backup_database(dbpath,backup)
        self.db=database(dbpath)
        previous_source=getcfg(self.db,'source')
        if previous_source and previous_source!=str(self.src):raise Blocked('Рабочая база относится к другой папке источника. Верните исходную папку.')
        setcfg(self.db,'source',str(self.src))
        exports=self.db.execute('SELECT COUNT(*) FROM exports').fetchone()[0]
        old=getcfg(self.db,'destination');old_volume=getcfg(self.db,'destination_volume')
        if exports or (self.state/'intent.json').exists():
            same=(old==str(self.dst) and old_volume in (None,self.volume_id))
            if os.name=='nt' and old and old_volume==self.volume_id:
                try:same=same or str(Path(old).relative_to(Path(old).anchor)).casefold()==str(self.dst.relative_to(self.dst.anchor)).casefold()
                except ValueError:pass
            if self.analysis_mode and old==str(self.dst):same=True
            if not same:raise Blocked('В проекте уже есть записанные книги или незавершённая запись. Для смены накопителя нужен отдельный проект.')
        # An analysis-only run with no exports is independent of test disk identity.
        if not self.analysis_mode or not exports:
            setcfg(self.db,'destination',str(self.dst))
            if self.volume_id is not None:setcfg(self.db,'destination_volume',self.volume_id)
        setcfg(self.db,'version',VERSION)
        if mode=='verify':self.db.commit();return
        old_format=getcfg(self.db,'output_format') or 'fb2';old_level=int(getcfg(self.db,'zip_level') or 6)
        if exports or (self.state/'intent.json').exists():
            if self.output_format!=old_format or (old_format=='fb2.zip' and self.zip_level!=old_level):raise Blocked('Формат/уровень ZIP уже записанной библиотеки менять нельзя. Выберите прежние настройки или новый проект.')
        setcfg(self.db,'output_format',self.output_format);setcfg(self.db,'zip_level',str(self.zip_level))
        signature=json.dumps(sorted(self.excluded),ensure_ascii=False);previous=getcfg(self.db,'filters')
        if previous is None and signature==json.dumps(sorted(EXCLUDED),ensure_ascii=False):previous=signature
        if previous!=signature and self.db.execute('SELECT 1 FROM books LIMIT 1').fetchone():
            self.db.commit();backup=self.state/('backup-before-filters-'+str(time.time_ns())+'.sqlite3');backup_database(dbpath,backup)
            self.say('Подготовка',0,0,'Изменены фильтры: пересчёт сохранённых метаданных')
            for r in self.db.execute("SELECT uid,status,reason,meta FROM books WHERE status IN ('keep','genre','foreign')"):
                self.tick();m=json.loads(r['meta']);bad=excluded_reasons(m,self.excluded)
                if bad and r['status']!='genre':
                    self.db.execute('INSERT OR REPLACE INTO filter_previous VALUES(?,?,?)',(r['uid'],r['status'],r['reason']));self.db.execute("UPDATE books SET status='genre',reason=? WHERE uid=?",(bad,r['uid']))
                elif r['status']=='genre' and not bad:
                    prev=self.db.execute('SELECT status,reason FROM filter_previous WHERE uid=?',(r['uid'],)).fetchone()
                    if prev:self.db.execute('UPDATE books SET status=?,reason=? WHERE uid=?',(*prev,r['uid']));self.db.execute('DELETE FROM filter_previous WHERE uid=?',(r['uid'],))
                    else:self.db.execute("UPDATE books SET status='retry',reason='Изменён жанровый фильтр' WHERE uid=?",(r['uid'],));self.db.execute('DELETE FROM reviewed WHERE uid=?',(r['uid'],))
                elif bad:self.db.execute('UPDATE books SET reason=? WHERE uid=?',(bad,r['uid']))
            self.db.execute('DELETE FROM plan')
        old_policy=getcfg(self.db,'language_policy') or 'ru';new_policy='ru' if self.russian_only else 'all'
        if old_policy!=new_policy:
            self.say('Подготовка',0,0,'Изменён языковой фильтр: выборочная перепроверка')
            self.db.execute('DELETE FROM filter_previous WHERE uid NOT IN (SELECT uid FROM exports)')
            if self.russian_only:
                self.db.execute("UPDATE books SET status='retry',reason='Изменён языковой фильтр' WHERE status='keep' AND uid NOT IN (SELECT uid FROM exports)")
            self.db.execute('DELETE FROM plan')
        if not self.russian_only:self.db.execute("UPDATE books SET status='retry',reason='Включены все языки' WHERE status='foreign' AND uid NOT IN (SELECT uid FROM exports)")
        setcfg(self.db,'language_policy',new_policy);setcfg(self.db,'filters',signature);self.db.commit()
        if self.retry_errors:self.db.execute("DELETE FROM reviewed WHERE uid IN (SELECT uid FROM books WHERE status='error')");self.db.commit()
        (self.state/'settings_snapshot.json').write_text(json.dumps(dict(version=VERSION,source=str(self.src),destination=str(self.dst),workers=self.workers,analysis_cluster=self.analysis_cluster,quality_profile=self.quality_profile,max_level=self.max_level,buffer_mib=self.buffer_max//1024**2,buffer_gib=self.buffer_max/1024**3,limit=self.limit,reserve=self.reserve,filters=sorted(self.excluded),language_policy=new_policy),ensure_ascii=False,indent=2),encoding='utf-8')
    def index_for(self,p,member):
        r=self.db.execute('SELECT data FROM idx WHERE archive=? AND member=?',(p.name.casefold(),Path(member).stem.casefold())).fetchone();return json.loads(r[0]) if r else {}
    def save_book(self,uid,source,member,ordinal,st,r):
        old=self.db.execute('SELECT source,member,ordinal FROM books WHERE uid=?',(uid,)).fetchone()
        if old and tuple(old)!=(source,member,ordinal):raise Blocked('Конфликт исходных идентификаторов после переноса архива. Существующая запись сохранена: '+source+'/'+member)
        self.db.execute('INSERT OR REPLACE INTO books VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(uid,source,member,ordinal,st,r['status'],r.get('reason',''),json.dumps(r.get('meta',{}),ensure_ascii=False),r.get('rawsha',''),r.get('textsha',''),r.get('size',0),json.dumps(r.get('sizes',[])),json.dumps(r.get('counts',[])),r.get('quality',0)))
    def retain_historical(self,uid,event):
        self.db.execute("INSERT OR IGNORE INTO source_history SELECT uid,status,reason,?,? FROM books WHERE uid=?",(event,time.strftime('%Y-%m-%d %H:%M:%S'),uid))
        self.db.execute("UPDATE books SET status='historical',reason=? WHERE uid=?",(event,uid))
        self.db.execute('UPDATE source_history SET event=? WHERE uid=?',(event,uid))
    def discard_unexported_source(self,rel):
        for table in ('reviewed','filter_previous','review_warnings'):
            self.db.execute('DELETE FROM '+table+' WHERE uid IN (SELECT b.uid FROM books b WHERE b.source=? AND NOT EXISTS(SELECT 1 FROM exports e WHERE e.uid=b.uid))',(rel,))
        self.db.execute('DELETE FROM books WHERE source=? AND NOT EXISTS(SELECT 1 FROM exports e WHERE e.uid=books.uid)',(rel,))
    def mark_missing_source(self,rel):
        # Missing from a successfully enumerated source tree, not proof of deletion.
        with self.db:
            for r in self.db.execute("SELECT b.uid FROM books b JOIN exports e ON e.uid=b.uid WHERE b.source=? AND b.status<>'historical'",(rel,)).fetchall():
                self.tick();self.retain_historical(r['uid'],'Исходный архив не найден при обходе')
            self.discard_unexported_source(rel)
            self.db.execute("UPDATE sources SET complete=0,error='Источник не найден при обходе' WHERE path=?",(rel,))
    def rebase_archive(self,p,rel,st,old_rel=None):
        """Pin former exports; match exact originals only; never overwrite a historical book."""
        if (self.state/'intent.json').exists():raise Blocked('Сначала завершите восстановление незаконченной записи в режиме обновления.')
        old_rel=old_rel or rel
        rows=self.db.execute('SELECT b.*,e.rawsha exported_sha FROM books b JOIN exports e ON e.uid=b.uid WHERE b.source=? ORDER BY (b.status=\'historical\'),b.uid',(old_rel,)).fetchall()
        matches=[];unmatched=[];used=set();hashes={}
        self.say('Подготовка',0,len(rows),'Проверка прежних книг: '+p.name)
        try:
            with contextlib.ExitStack() as es:
                z=es.enter_context(zipfile.ZipFile(p)) if p.suffix.lower()=='.zip' else None
                infos=z.infolist() if z else None
                byname=collections.defaultdict(list)
                if z:
                    for i,x in enumerate(infos):
                        if not x.is_dir() and x.filename.lower().endswith('.fb2'):byname[x.filename].append(i)
                else:byname[p.name].append(0)
                for n,r in enumerate(rows,1):
                    self.tick();ordinals=byname.get(r['member'],[]);reason='Книга отсутствует в текущем архиве' if not ordinals else 'Неоднозначное имя книги в текущем архиве'
                    if len(ordinals)==1:
                        i=ordinals[0]
                        if i not in hashes:
                            h=hashlib.sha256()
                            with (z.open(infos[i]) if z else p.open('rb')) as f:
                                while True:
                                    self.tick();chunk=f.read(1024*1024)
                                    if not chunk:break
                                    h.update(chunk)
                            hashes[i]=h.hexdigest()
                        if i not in used and r['rawsha'] and r['rawsha']==r['exported_sha']==hashes[i]:
                            matches.append((i,st,rel,r['uid']));used.add(i);continue
                        reason='Байты оригинала изменились или совпадение неоднозначно'
                    unmatched.append((r['uid'],reason))
                    if n%100==0 or n==len(rows):self.say('Подготовка',n,len(rows),'Проверка прежних книг: '+p.name)
        except (OSError,zipfile.BadZipFile,RuntimeError) as e:raise Blocked('Не удалось проверить изменённый архив: '+rel+' — '+str(e)) from e
        if stamp(p)!=st:raise Blocked('Архив изменился во время проверки: '+rel)
        self.db.execute('SAVEPOINT rebase_archive')
        try:
            self.discard_unexported_source(old_rel)
            for uid,reason in unmatched:self.retain_historical(uid,reason)
            for i,newstamp,newrel,uid in matches:
                h=self.db.execute('SELECT prior_status,prior_reason FROM source_history WHERE uid=?',(uid,)).fetchone()
                if h:
                    self.db.execute('UPDATE books SET status=?,reason=? WHERE uid=?',(*h,uid));self.db.execute('DELETE FROM source_history WHERE uid=?',(uid,))
                self.db.execute('UPDATE books SET ordinal=?,stamp=?,source=? WHERE uid=?',(i,newstamp,newrel,uid))
            if old_rel!=rel:self.db.execute('DELETE FROM sources WHERE path=?',(old_rel,))
            self.db.execute('INSERT OR REPLACE INTO sources VALUES(?,?,0,?)',(rel,st,''))
            self.db.execute('RELEASE rebase_archive');self.db.commit()
        except BaseException:
            self.db.execute('ROLLBACK TO rebase_archive');self.db.execute('RELEASE rebase_archive');raise
        self.say('Подготовка',len(rows),len(rows),f'{p.name}: совпало {len(matches):,}; сохранено исторических {len(unmatched):,}')
    def scan(self):
        source_volume=volume_identity(self.src)
        old_volume=getcfg(self.db,'source_volume')
        if old_volume and old_volume!=source_volume:raise Blocked('Том источника изменился. Верните прежний накопитель.')
        setcfg(self.db,'source_volume',source_volume);self.db.commit()
        if self.index is None:
            indices=sorted(self.src.rglob('*.inpx'))
            if len(indices)==1:self.index=indices[0]
            elif len(indices)>1:raise Blocked('Найдено несколько INPX. Выберите один в главном окне до запуска.')
        if self.index:
            old=getcfg(self.db,'index');new=str(self.index.resolve())+':'+stamp(self.index)
            if old and old!=new and old.rsplit(':',2)[-2:]!=new.rsplit(':',2)[-2:]:
                self.db.commit();backup_database(self.state/'state.sqlite3',self.state/('backup-before-index-'+str(time.time_ns())+'.sqlite3'))
            read_index(self.db,self.index,self.stop,self.say,self.pause)
        elif getcfg(self.db,'index'):
            if not self.db.execute('SELECT 1 FROM idx LIMIT 1').fetchone():raise Blocked('В прежней базе отсутствует INPX. Выберите исходный индекс.')
            self.say('Подготовка',0,0,'Используется сохранённый индекс INPX')
        paths=list(discover(self.src));manifests=md5_manifest(self.src);total=len(paths)
        if not paths:raise Blocked('Не найдены ZIP или FB2')
        seen={str(p.relative_to(self.src)) for p in paths};old_sources={r['path']:dict(r) for r in self.db.execute('SELECT * FROM sources')}
        missing=set(old_sources)-seen
        if missing:
            # The trailing range ZIP of an extended distribution may have a new name.
            # Accept only a unique new archive containing EVERY previously indexed member.
            # rebase_archive verifies the raw hashes of every previously exported member.
            fresh={str(p.relative_to(self.src)):p for p in paths if str(p.relative_to(self.src)) not in old_sources and p.suffix.lower()=='.zip'}
            names={}
            for rel,p in fresh.items():
                self.tick()
                try:
                    with zipfile.ZipFile(p) as z:names[rel]={x.filename for x in z.infolist() if not x.is_dir() and x.filename.lower().endswith('.fb2')}
                except (OSError,zipfile.BadZipFile):continue
            replacements={}
            for old_rel in sorted(missing):
                self.tick();members={r[0] for r in self.db.execute('SELECT member FROM books WHERE source=? AND status<>\'historical\'',(old_rel,))}
                candidates=[rel for rel,v in names.items() if members and members<=v]
                if not old_sources[old_rel]['complete'] or len(candidates)!=1 or candidates[0] in replacements.values():
                    self.mark_missing_source(old_rel);continue
                replacements[old_rel]=candidates[0]
            for old_rel,rel in replacements.items():
                p=fresh[rel];self.rebase_archive(p,rel,stamp(p),old_rel)
                old_sources.pop(old_rel);old_sources[rel]=dict(self.db.execute('SELECT * FROM sources WHERE path=?',(rel,)).fetchone())
        self.scan_total=0;self.scan_done=0;descriptors=[];needed=0
        self.say('Подготовка',0,total,'Поиск новых файлов и записей для повторной проверки')
        lang_sql="""(b.status='keep' AND b.reason='Неопределённый язык') OR (NOT EXISTS(SELECT 1 FROM reviewed oldv WHERE oldv.uid=b.uid AND oldv.version='3.3.0') AND ((b.status='keep' AND lower(coalesce(json_extract(b.meta,'$.lang'),'')) NOT IN ('ru','rus','ru-ru','ru_ru','russian','русский','рус','рус.')) OR (b.status='foreign' AND lower(coalesce(json_extract(b.meta,'$.lang'),'')) IN ('ru','rus','ru-ru','ru_ru','russian','русский','рус','рус.','','und'))))"""
        condition="b.status='retry' OR (NOT EXISTS(SELECT 1 FROM reviewed v WHERE v.uid=b.uid AND v.version=CASE WHEN b.status='error' THEN ? ELSE ? END) AND (b.status='error'"+(' OR '+lang_sql if self.review_languages and self.russian_only else '')+'))'
        for pi,p in enumerate(paths,1):
            self.tick();rel=str(p.relative_to(self.src));st=stamp(p);old=old_sources.get(rel);same=old and old['stamp']==st;complete=same and old['complete'] and not old['error']
            if complete:
                n=self.db.execute('SELECT COUNT(*) FROM books WHERE source=? AND status<>\'historical\'',(rel,)).fetchone()[0]
                # Existing complete archive: use saved ordinal and UID, do not rehash the whole ZIP.
                candidates=[dict(r) for r in self.db.execute('SELECT b.* FROM books b WHERE b.source=? AND b.status<>\'historical\' AND ('+condition+') ORDER BY b.ordinal',(rel,ERROR_REVIEW_VERSION,REVIEW_VERSION))]
                self.scan_total+=n;self.scan_done+=n-len(candidates);needed+=len(candidates)
                if candidates:descriptors.append((p,rel,st,True,candidates,None,False))
            else:
                if old and (not same or old['error']=='Источник не найден при обходе'):
                    self.rebase_archive(p,rel,st)
                self.db.execute('INSERT OR REPLACE INTO sources VALUES(?,?,0,?)',(rel,st,''))
                # Partial source: already committed rows are resumable; deterministic errors are
                # retried once when the old algorithm did not yet review them.
                done={r[0] for r in self.db.execute("SELECT b.uid FROM books b WHERE b.source=? AND b.stamp=? AND b.status NOT IN ('retry','historical') AND (b.status<>'error' OR EXISTS(SELECT 1 FROM reviewed v WHERE v.uid=b.uid AND v.version=?))",(rel,st,ERROR_REVIEW_VERSION))}
                try:
                    if p.suffix.lower()=='.zip':
                        with zipfile.ZipFile(p) as z:n=sum(not x.is_dir() and x.filename.lower().endswith('.fb2') for x in z.infolist())
                    else:n=1
                except (OSError,zipfile.BadZipFile) as e:
                    self.db.execute('UPDATE sources SET error=? WHERE path=?',(str(e),rel));n=0
                self.scan_total+=n;self.scan_done+=len(done);needed+=max(0,n-len(done));descriptors.append((p,rel,st,False,None,done,bool(manifests.get(p.name.casefold()))))
            self.say('Подготовка',pi,total,p.name)
        self.db.commit();self.say('Анализ книг',self.scan_done,self.scan_total,f'Повторная/новая обработка: {needed:,}; остальные результаты сохранены');self.emit_metrics(True)
        if not descriptors:
            if not self.db.execute("SELECT 1 FROM books WHERE status='keep' LIMIT 1").fetchone() and not self.db.execute('SELECT 1 FROM exports LIMIT 1').fetchone():raise Blocked('Нет пригодных книг; проверьте исходники и отчёт.')
            return
        # Single sequential reader + a bounded shared byte/slot budget + global worker pool.
        # The writer is the engine thread; it never reads a ZIP or computes a full archive hash.
        q=queue.Queue();cancel=threading.Event();cond=threading.Condition();buffered=0;slots=0;max_slots=min(256,max(8,self.workers*12));limit_pending=max(4,self.workers*5)
        def reader_tick():
            if cancel.is_set() or self.stop.is_set():raise Stop()
            while self.pause.is_set():
                if cancel.wait(.15) or self.stop.is_set():raise Stop()
        def reserve(n):
            nonlocal buffered,slots
            start=time.monotonic()
            with cond:
                while True:
                    reader_tick();cap=self.resource_budget()
                    if slots<max_slots and (buffered==0 or buffered+n<=cap) and (not self.memory_pressure or buffered==0):
                        buffered+=n;slots+=1;self.queue_bytes=buffered;self.queue_count=slots;break
                    cond.wait(.1)
            self.perf['queue_wait_s']+=time.monotonic()-start
        def release(n):
            nonlocal buffered,slots
            with cond:
                buffered=max(0,buffered-n);slots=max(0,slots-1);self.queue_bytes=buffered;self.queue_count=slots;cond.notify_all()
        def reader():
            # Read-only SQLite connection: index queries don't block the writer's transaction.
            rdb=None
            try:
                rdb=sqlite3.connect((self.state/'state.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=30);rdb.row_factory=sqlite3.Row
                for p,rel,st,was_complete,candidates,done,need_hash in descriptors:
                    reader_tick();self.reader_phase='Подготовка '+p.name;error=''
                    try:
                        if stamp(p)!=st:raise ValueError('Исходный архив изменился до чтения')
                        if need_hash:
                            self.reader_phase='MD5 '+p.name;start=time.monotonic();h=hashlib.md5()
                            try:
                                with p.open('rb') as f:
                                    while True:
                                        reader_tick();chunk=f.read(4*1024*1024)
                                        if not chunk:break
                                        h.update(chunk)
                                if h.hexdigest().lower()!=manifests[p.name.casefold()].lower():raise ValueError('MD5 не совпадает')
                            finally:self.perf['hash_s']+=time.monotonic()-start
                        self.reader_phase='Чтение '+p.name
                        with contextlib.ExitStack() as es:
                            z=es.enter_context(zipfile.ZipFile(p)) if p.suffix.lower()=='.zip' else None
                            rawstream=es.enter_context(p.open('rb')) if z else None
                            infos=z.infolist() if z else None
                            stable={(r[0],r[1]):r[2] for r in rdb.execute("SELECT b.ordinal,b.member,b.uid FROM books b WHERE b.source=? AND b.status<>'historical'",(rel,))} if candidates is None else {}
                            if candidates is not None:
                                work=((r['ordinal'],r['member'],r['size'],r) for r in candidates)
                            elif z:
                                work=((i,x.filename,x.file_size,None) for i,x in enumerate(infos) if not x.is_dir() and x.filename.lower().endswith('.fb2'))
                            else:work=iter([(0,p.name,p.stat().st_size,None)])
                            for ordinal,member,size,prior in work:
                                reader_tick();uid=prior['uid'] if prior else stable.get((ordinal,member),sha((rel+'\0'+str(ordinal)+'\0'+member).encode('utf-8')))
                                if prior is None and (ordinal,member) not in stable:
                                    base=uid;attempt=0
                                    while rdb.execute("SELECT 1 FROM books WHERE uid=?",(uid,)).fetchone():
                                        attempt+=1;uid=sha((base+'\0'+st+'\0'+str(attempt)).encode('utf-8'))
                                if done is not None and uid in done:continue
                                size=max(0,int(size or 0));reserve(size)
                                try:
                                    start=time.monotonic()
                                    if z:
                                        if ordinal<0 or ordinal>=len(infos) or infos[ordinal].filename!=member:raise ValueError('Номер/имя FB2 в архиве не совпадает с рабочей базой')
                                        raw=read_payload(z,rawstream,infos[ordinal])
                                    else:raw=p.read_bytes()
                                    self.perf['read_s']+=time.monotonic()-start;self.read_bytes+=(raw.size if isinstance(raw,PackedFB2) else len(raw))
                                    ix=rdb.execute('SELECT data FROM idx WHERE archive=? AND member=?',(p.name.casefold(),Path(member).stem.casefold())).fetchone();idx=json.loads(ix[0]) if ix else {}
                                    kind='language' if prior and prior['status'] in ('keep','foreign') else 'repair' if prior and prior['status']=='error' else 'filter' if prior else 'scan'
                                    q.put(('task',(uid,rel,member,ordinal,st,size,raw,idx,prior,kind)));self.input_count=q.qsize()
                                except Stop:release(size);raise
                                except Exception as e:
                                    release(size);q.put(('read_error',(uid,rel,member,ordinal,st,size,prior,type(e).__name__+': '+str(e))));self.input_count=q.qsize()
                        if stamp(p)!=st:raise ValueError('Исходник изменился во время чтения')
                    except Stop:raise
                    except Exception as e:error=type(e).__name__+': '+str(e)
                    q.put(('end',(rel,error)));self.input_count=q.qsize()
            except Stop:pass
            except BaseException as e:q.put(('fatal',type(e).__name__+': '+str(e)))
            finally:
                if rdb:rdb.close()
                self.reader_phase='Чтение завершено';q.put(('done',None))
        pending={};inflight=collections.Counter();ends={};producer_done=False;dirty=0;last_commit=time.monotonic();archive_failures=[]
        def commit(force=False):
            nonlocal dirty,last_commit
            if force or dirty>=128 or (dirty and time.monotonic()-last_commit>=1):
                start=time.monotonic();self.db.commit();self.perf['commit_s']+=time.monotonic()-start;dirty=0;last_commit=time.monotonic()
                self.say('Анализ книг',self.scan_done,self.scan_total,f'Новых/повторных записей: {self.new_done:,} · {self.reader_phase}')
                self.emit_metrics()
        def finish_source(rel):
            nonlocal dirty
            if rel not in ends or inflight[rel]:return
            error=ends.pop(rel)
            if error:
                self.db.execute('UPDATE sources SET complete=0,error=? WHERE path=?',(error,rel));archive_failures.append((rel,error));self.last_error_detail=rel+': '+error
            else:self.db.execute("UPDATE sources SET complete=1,error='' WHERE path=?",(rel,))
            dirty+=1
        def save_result(task,r,read_failure=False):
            nonlocal dirty
            uid,rel,member,ordinal,st,size,prior,kind=task
            start=time.monotonic()
            if r.get('fatal'):raise Blocked(rel+'/'+member+': '+r['fatal'])
            if r.get('review_warning') or (read_failure and prior and prior['status'] in ('keep','foreign')):
                reason=r.get('review_warning',r.get('reason',''));self.db.execute('INSERT OR REPLACE INTO review_warnings VALUES(?,?,?,?)',(uid,rel,member,reason));self.last_error_detail=rel+'/'+member+': '+reason
                if not read_failure:self.db.execute('INSERT OR REPLACE INTO reviewed VALUES(?,?,?)',(uid,REVIEW_VERSION,kind))
            else:
                self.save_book(uid,rel,member,ordinal,st,r);self.db.execute('DELETE FROM review_warnings WHERE uid=?',(uid,))
                if not read_failure:self.db.execute('INSERT OR REPLACE INTO reviewed VALUES(?,?,?)',(uid,ERROR_REVIEW_VERSION if r['status']=='error' else REVIEW_VERSION,kind))
                if r['status']=='error':self.last_error_detail=rel+'/'+member+': '+r.get('reason','')
            self.perf['writer_s']+=time.monotonic()-start;self.scan_done+=1;self.new_done+=1;dirty+=1
        def collect(block=False):
            if not pending:return False
            ready,_=wait(tuple(pending),timeout=.1 if block else 0,return_when=FIRST_COMPLETED)
            for f in ready:
                task=pending.pop(f);uid,rel,member,ordinal,st,size,prior,kind=task
                try:r=f.result()
                except BrokenProcessPool as e:raise Blocked('Рабочий процесс аварийно завершился; уменьшите число процессов. Сохранённый прогресс доступен.') from e
                except Exception as e:r=dict(status='error',reason=type(e).__name__+': '+str(e),size=size)
                finally:release(size);inflight[rel]-=1
                save_result(task,r);finish_source(rel)
            self.pending_count=len(pending);return bool(ready)
        with ProcessPoolExecutor(max_workers=self.workers,mp_context=multiprocessing.get_context('spawn')) as pool:
            feeder=threading.Thread(target=reader,name='FB2 sequential reader',daemon=True);feeder.start()
            try:
                while not producer_done or pending:
                    self.tick();worked=collect();commit()
                    if len(pending)>=limit_pending or producer_done:
                        collect(True);commit();continue
                    start=time.monotonic()
                    try:tag,obj=q.get(timeout=.08 if pending else .2)
                    except queue.Empty:
                        if not pending:self.perf['idle_s']+=time.monotonic()-start
                        self.emit_metrics();continue
                    self.input_count=q.qsize()
                    if tag=='task':
                        uid,rel,member,ordinal,st,size,raw,idx,prior,kind=obj
                        task=(uid,rel,member,ordinal,st,size,prior,kind);f=pool.submit(analyze_worker,raw,idx,self.excluded,prior,kind,self.russian_only);pending[f]=task;inflight[rel]+=1;self.pending_count=len(pending);del raw,obj
                    elif tag=='read_error':
                        uid,rel,member,ordinal,st,size,prior,reason=obj;save_result((uid,rel,member,ordinal,st,size,prior,'read'),dict(status='error',reason=reason,size=size),True)
                    elif tag=='end':rel,error=obj;ends[rel]=error;finish_source(rel)
                    elif tag=='fatal':raise Blocked('Ошибка конвейера чтения: '+obj)
                    elif tag=='done':producer_done=True
                    commit()
                commit(True)
            finally:
                cancel.set()
                with cond:cond.notify_all()
                for f in pending:f.cancel()
                feeder.join();self.db.commit();self.queue_bytes=self.queue_count=self.input_count=self.pending_count=0
        self.emit_metrics(True)
        if archive_failures:raise Blocked('Есть непрочитанные или изменившиеся архивы; планирование остановлено: '+', '.join(a for a,_ in archive_failures[:5]))
        if not self.db.execute("SELECT 1 FROM books WHERE status='keep' LIMIT 1").fetchone() and not self.db.execute('SELECT 1 FROM exports LIMIT 1').fetchone():raise Blocked('Нет пригодных книг; проверьте исходники и отчёт.')
    def sync_directory(self,path):
        # Windows has no portable Python directory fsync. Retain existing file fsync.
        if os.name!='nt':
            fd=os.open(path,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
            try:os.fsync(fd)
            finally:os.close(fd)
    def save_intents(self,intent,records):
        itmp=intent.with_suffix('.tmp')
        data=records[0] if self.write_batch==1 else dict(batch_version=1,records=records)
        with itmp.open('w',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
        os.replace(itmp,intent)
        self.sync_directory(intent.parent)
    def commit_intents(self,intent,records):
        if not records:return
        self.check_volume(True)
        t0=time.monotonic()
        with self.db:
            self.db.executemany('INSERT OR REPLACE INTO exports VALUES(?,?,?,?,?,?)',((i['uid'],i['path'],i['level'],i['size'],i['digest'],i['rawsha']) for i in records))
        self.perf['commit_s']+=time.monotonic()-t0
        intent.unlink();self.sync_directory(intent.parent);records.clear()
    def recover_intent(self):
        self.check_volume(True);intent=self.state/'intent.json'
        if intent.exists():
            data=json.loads(intent.read_text(encoding='utf-8'))
            records=data['records'] if data.get('batch_version')==1 else [data]
            if not isinstance(records,list) or not 1<=len(records)<=64:raise Blocked('Некорректный журнал записи')
            recovered=[];temps=[]
            for i in records:
                self.tick();p=self.dst/safe_relative(i['path'])
                if p.is_symlink():raise Blocked('Ссылка в журнале записи: '+str(p))
                if p.exists():
                    if not p.is_file() or p.stat().st_size!=i['size'] or hash_file(p,stop=self.stop)!=i['digest']:raise Blocked('Конфликт при восстановлении журнала: '+str(p))
                    recovered.append(i)
                tmp=p.parent/('.fb2sorter-'+i['uid'][:20]+'.tmp')
                if tmp.is_file() and not tmp.is_symlink():temps.append(tmp)
            with self.db:
                self.db.executemany('INSERT OR REPLACE INTO exports VALUES(?,?,?,?,?,?)',((i['uid'],i['path'],i['level'],i['size'],i['digest'],i['rawsha']) for i in recovered))
            for tmp in temps:tmp.unlink()
            intent.unlink();self.sync_directory(intent.parent)
    def choose(self,analysis_only=False):
        self.say('Планирование',0,0,'Нормализация авторов, серий и метаданных')
        # No source data is read during normalization/planning. Preserve original metadata.
        rows=self.db.execute("SELECT b.* FROM books b JOIN sources s ON b.source=s.path WHERE b.status='keep' AND s.complete=1 ORDER BY b.quality DESC,b.size DESC,b.uid").fetchall()
        normalizer=Normalizer(self.db,rows,self.state,self.tick,lambda name:bool(cross_series(name,self.series)),progress=lambda n,t,msg:self.say('Планирование',n,t,msg))
        norm_steps=7*len(rows);plan_steps=max(1,9*len(rows))
        existing={r['uid']:dict(r) for r in self.db.execute('SELECT * FROM exports')}
        retained=[];raw_seen={r[0] for r in self.db.execute("SELECT e.rawsha FROM exports e JOIN books b ON e.uid=b.uid WHERE b.status<>'keep' AND e.rawsha<>''")};text_seen=set();relaxed_seen=set();duplicates={};dedup_bytes=0;translator_groups=collections.defaultdict(set)
        # Existing managed files take precedence over new duplicates. Do not silently delete
        # an already exported edition because a new normalization rule was added.
        ordered=sorted(rows,key=lambda r:r['uid'] not in existing) if existing else rows
        for ri,r in enumerate(ordered,1):
            if ri%1000==0:self.say('Планирование',norm_steps+ri,plan_steps,'Сравнение произведений')
            self.tick();m=normalizer.apply(json.loads(r['meta']),record=True);raw=r['rawsha'];txt=r['textsha']
            # Repaired files with missing meaningful imagery never participate in weak equivalence.
            tk=(tuple(sorted(key(a) for a in m['authors'])),key(m['title']),txt) if txt and m['title'] and not m.get('_repair') else None
            rt=m.get('_textsha_v33');rk=(tuple(sorted(key(a) for a in m['authors'])),key(m['title']),rt) if rt and m['title'] and not m.get('_repair') else None
            if r['uid'] not in existing and ((raw and raw in raw_seen) or (tk and tk in text_seen) or (rk and rk in relaxed_seen)):
                duplicates[r['uid']]='Точный файл' if raw and raw in raw_seen else 'Эквивалентный текст и иллюстрации' if tk and tk in text_seen else 'Эквивалентный текст, изображения и структура без отступов';dedup_bytes+=r['size'];continue
            if raw:raw_seen.add(raw)
            if tk:text_seen.add(tk)
            if rk:relaxed_seen.add(rk)
            retained.append(r)
            if m['translators'] and m['title']:translator_groups[(tuple(sorted(key(a) for a in m['authors'])),key(m['title']))].add(tuple(sorted(key(t) for t in m['translators'])))
        normalization=normalizer.report()
        for r in self.db.execute('SELECT e.uid,b.status,s.complete,b.rawsha,e.rawsha eraw FROM exports e LEFT JOIN books b ON e.uid=b.uid LEFT JOIN sources s ON b.source=s.path'):
            if (r['status']!='historical' and (r['complete']!=1 or r['status'] in ('error','retry'))) or r['rawsha']!=r['eraw']:raise Blocked('Обновление остановлено: источник ранее сохранённой книги недоступен, изменился или повреждён.')
        pinned={};preserved_excluded=0;author_folders=collections.defaultdict(set);series_folders=collections.defaultdict(set)
        def series_id(m):
            s=m['series'];u=universe_path(s);c=cross_series(s,self.series)
            return ('universe',tuple(map(key,u or (c,)))) if u or c else ('author',key(m['author']),key(s))
        for b in self.db.execute("SELECT b.uid,b.status,b.rawsha,b.meta FROM books b JOIN exports e ON b.uid=e.uid WHERE b.status IN ('keep','genre','foreign','historical')"):
            self.tick()
            e=existing[b['uid']];p=self.dst/safe_relative(e['path'])
            if b['rawsha']!=e['rawsha']:raise Blocked('Изменился источник ранее записанной книги: '+str(p))
            if b['status'] in ('genre','foreign','historical'):
                if not p.is_file() or p.stat().st_size!=e['size'] or hash_file(p,stop=self.stop)!=e['digest']:
                    raise Blocked('Ранее записанная книга теперь исключена фильтром, но изменилась или отсутствует: '+str(p))
                preserved_excluded+=int(b['status']!='historical')
            # Existing path/quality remains unchanged. Only explicit new projects can reorganize
            # already written files. A missing previously accepted file may be rewritten.
            if u16(str(p))>240:raise Blocked('Ранее записанный путь слишком длинный: '+str(p))
            pinned[b['uid']]=[e['path'],e['level'],e['size']]
            m=normalizer.apply(json.loads(b['meta']));sid=series_id(m);parts=safe_relative(e['path']).parent.parts
            if sid[0]=='universe' and parts and parts[0]=='Межавторские серии':series_folders[sid].add(parts)
            elif sid[0]=='author' and m['author']!='Неизвестный автор' and len(parts)>=2 and (parts[0] in ('A-Z','0-9','Прочее') or len(parts[0])==1 and 'А'<=parts[0]<='Я'):
                author_folders[key(m['author'])].add(parts[:2]);series_folders[sid].add(parts)
        used={key(v[0]) for v in pinned.values()};paths={u:v[0] for u,v in pinned.items()}
        known={key(r['path']) for r in existing.values()}
        if self.dst.exists() and not analysis_only:
            for p in self.dst.rglob('*'):
                self.tick()
                if p.is_symlink():raise Blocked('Символьные ссылки в назначении не поддерживаются')
                if p.is_file() and key(str(p.relative_to(self.dst))) not in known and not p.name.startswith('.fb2sorter-') and p.name!='.DS_Store' and not p.name.startswith('._'):
                    raise Blocked('В папке назначения есть файл, не принадлежащий этой рабочей базе: '+str(p)+'. Выберите отдельную пустую папку или прежнюю рабочую базу.')
        for ri,r in enumerate(sorted(retained,key=lambda x:x['uid']),1):
            self.tick()
            if ri%1000==0:self.say('Планирование',norm_steps+len(rows)+ri,plan_steps,'Построение путей')
            if r['uid'] in pinned:continue
            m=normalizer.apply(json.loads(r['meta']));sid=series_id(m);hints=series_folders.get(sid,set());hint=None
            if len(hints)==1:hint=next(iter(hints))
            elif sid[0]=='author' and len(author_folders.get(key(m['author']),set()))==1:
                hint=next(iter(author_folders[key(m['author'])]))+(() if not m['series'] and m.get('_flat') else (folder_name(m['series'] or 'Вне серий'),))
            paths[r['uid']]=make_path(m,r['uid'],self.dst,self.series,used,hint,extension="."+self.output_format)
        c=self.analysis_cluster if analysis_only else cluster_size(nearest(self.dst));self.plan_cluster=c;old_alloc=0
        for r in existing.values():
            p=self.dst/safe_relative(r['path'])
            if p.is_file():old_alloc+=alloc(p.stat().st_size,c)
        budget=max(0,self.limit-self.reserve) if analysis_only else min(self.limit,max(0,shutil.disk_usage(nearest(self.dst)).free+old_alloc-self.reserve))
        overhead=dir_overhead(paths.values(),c)
        if self.dst.exists() and not analysis_only:
            planned_dirs={str(d) for p in paths.values() for d in Path(p).parents if str(d)!='.'}
            overhead+=sum(c for d in self.dst.rglob('*') if d.is_dir() and str(d.relative_to(self.dst)) not in planned_dirs)
        sizes={r['uid']:json.loads(r['sizes']) for r in retained};counts={r['uid']:json.loads(r['counts']) for r in retained}
        if any(len(v)!=len(LEVELS)+1 or not all(isinstance(n,int) and n>0 for n in v) for v in sizes.values()):raise Blocked('В базе есть неполные размеры FB2. Требуется повторный анализ соответствующих записей.')
        plans={r['uid']:[paths[r['uid']],0,sizes[r['uid']][0]] for r in retained};plans.update(pinned)
        if self.output_format=='fb2.zip':
            # Exact preflight, one source archive open at a time. Never reuse its compressed stream.
            new=sorted((r for r in retained if r['uid'] not in pinned),key=lambda r:(r['source'],r['ordinal']))
            current=None;z=None
            try:
                for n,r in enumerate(new,1):
                    self.tick();source=self.src/safe_relative(r['source'])
                    if source!=current:
                        if z:z.close();z=None
                        current=source;z=zipfile.ZipFile(source) if source.suffix.lower()=='.zip' else None
                    if stamp(source)!=r['stamp']:raise Blocked('Источник изменился после анализа: '+str(source))
                    if z:
                        info=z.infolist()[r['ordinal']]
                        if info.filename!=r['member']:raise Blocked('Имя книги изменилось после анализа')
                        raw=z.read(info)
                    else:raw=source.read_bytes()
                    raw,_=prepare_export(raw,json.loads(r['meta']),r['rawsha'],0,sizes[r['uid']][0])
                    plans[r['uid']][2]=len(zip_book(raw,self.zip_level))
                    if n%20==0 or n==len(new):self.say('Расчёт ZIP',n,len(new),'Пробное сжатие без изменения изображений')
            finally:
                if z:z.close()
        total=sum(alloc(p[2],c) for p in plans.values())+overhead;baseline=total;logical_baseline=sum(p[2] for p in plans.values())
        maxlevel={'auto':5,'original':0,'high':2,'compact':5,'custom':self.max_level}[self.quality_profile]
        compact=self.quality_profile=='compact'
        if self.output_format=='fb2.zip':maxlevel=0
        # Mildest profile first. For compact choose all beneficial changes; otherwise stop as
        # soon as budget is met. Existing exports are pinned and never automatically degraded.
        for level in range(1,maxlevel+1):
            if total<=budget and not compact:break
            self.tick();choices=[]
            for uid,p in plans.items():
                if uid in pinned:continue
                n=sizes[uid][level];saving=alloc(p[2],c)-alloc(n,c)
                if saving>0:choices.append((saving,uid,n))
            choices.sort(reverse=True)
            for saving,uid,n in choices:
                if total<=budget and not compact:break
                plans[uid][1:]=[level,n];total-=saving
        self.tick();self.db.execute('DELETE FROM plan');self.db.executemany('INSERT INTO plan VALUES(?,?,?,?)',((uid,*p) for uid,p in plans.items()));self.db.commit()
        stat=dict(books=len(plans),existing_books=sum(u in existing for u in plans),new_books=sum(u not in existing for u in plans),preserved_excluded=preserved_excluded,historical_books=self.db.execute("SELECT COUNT(*) FROM source_history").fetchone()[0],duplicates=len(duplicates),dedup_bytes=dedup_bytes,translation_groups=sum(len(g)>1 for g in translator_groups.values()),optimized_images=sum(counts[r['uid']][plans[r['uid']][1]] for r in retained if len(counts[r['uid']])>plans[r['uid']][1]),short_paths=sum('…' in p[0] or p[0].startswith('Резерв') for p in plans.values()),baseline=baseline,logical_baseline=logical_baseline,estimated=total,logical=sum(p[2] for p in plans.values()),budget=budget,cluster=c,directory_overhead=overhead,feasible=total<=budget,optimized=sum(p[1]>0 for p in plans.values()),output_format=self.output_format,zip_level=self.zip_level,hypothetical=bool(analysis_only),quality_profile=self.quality_profile,normalization=normalization)
        stat['run_id']=self.run_info['id'] if self.run_info else None
        tmp=self.state/'plan.json.tmp';tmp.write_text(json.dumps(stat,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,self.state/'plan.json');self.current_plan=stat
        with (self.state/'duplicates.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['UID','Причина']);w.writerows(duplicates.items())
        self.metrics({'plan':stat});self.say('План готов',len(retained),len(retained),f'{total/GB:.3f} ГБ / {budget/GB:.3f} ГБ; дубликатов: {len(duplicates):,}')
        return stat
    def export(self,stat):
        if stat.get('hypothetical'):raise Blocked('Перед записью требуется пересчёт под реальный накопитель.')
        if not stat['feasible']:raise Blocked('Библиотека не помещается даже после допустимой оптимизации. Запись не начата.')
        self.check_volume(True);self.dst.mkdir(parents=True,exist_ok=True);c=stat['cluster'];rows=self.db.execute('SELECT p.*,b.source,b.member,b.ordinal,b.stamp,b.rawsha,b.meta,b.size original_size,b.sizes payload_sizes FROM plan p JOIN books b ON p.uid=b.uid ORDER BY b.source,b.ordinal').fetchall();total=len(rows)
        existing={r['uid']:dict(r) for r in self.db.execute('SELECT * FROM exports')};wanted={r['uid']:r for r in rows};intent=self.state/'intent.json'
        if intent.exists():raise Blocked('Сначала восстановите незавершённую операцию записи')
        pending_intents=[];last_batch=time.monotonic()
        # Never silently remove or relocate already managed FB2s. Existing exports are pinned by
        # the planner. User's current v3.2 database has no exports, so a new layout is safe.
        for uid,e in existing.items():
            r=wanted.get(uid)
            if not r or any(r[k]!=e[k] for k in ('path','level','rawsha','size')):raise Blocked('Новый план меняет ранее записанный файл. Требуется отдельный проект: '+e['path'])
        start_free=shutil.disk_usage(self.dst).free;existing_bytes=sum(alloc((self.dst/safe_relative(e['path'])).stat().st_size,c) for e in existing.values() if (self.dst/safe_relative(e['path'])).is_file());written=0
        q=queue.Queue();cond=threading.Condition();cancel=threading.Event();buffered=0;slots=0;max_slots=min(64,max(4,self.workers*3))
        def reader_tick():
            if cancel.is_set() or self.stop.is_set():raise Stop()
            while self.pause.is_set():
                if cancel.wait(.15) or self.stop.is_set():raise Stop()
        def reserve(n):
            nonlocal buffered,slots
            start=time.monotonic()
            with cond:
                while True:
                    reader_tick();cap=self.resource_budget()
                    if slots<max_slots and (buffered==0 or buffered+n<=cap) and (not self.memory_pressure or buffered==0):
                        buffered+=n;slots+=1;self.queue_bytes=buffered;self.queue_count=slots;break
                    cond.wait(.1)
            self.perf['queue_wait_s']+=time.monotonic()-start
        def release(n):
            nonlocal buffered,slots
            with cond:
                buffered=max(0,buffered-n);slots=max(0,slots-1);self.queue_bytes=buffered;self.queue_count=slots;cond.notify_all()
        def reader(pool):
            current=None;current_stamp=None;z=None;rawstream=None;infos=None
            try:
                for n,r in enumerate(rows,1):
                    reader_tick();p=self.dst/safe_relative(r['path']);e=existing.get(r['uid'])
                    if e and p.is_file():reserve(0);q.put(('cached',(n,r,0,None)));self.input_count=q.qsize();continue
                    source=self.src/safe_relative(r['source'])
                    if source!=current:
                        if current is not None and stamp(current)!=current_stamp:raise Blocked('Исходный архив изменился во время записи: '+str(current))
                        if z:z.close();z=None
                        if rawstream:rawstream.close();rawstream=None
                        if stamp(source)!=r['stamp']:raise Blocked('Исходный архив изменился после анализа: '+str(source))
                        current=source;current_stamp=r['stamp'];z=zipfile.ZipFile(source) if source.suffix.lower()=='.zip' else None;rawstream=source.open('rb') if z else None;infos=z.infolist() if z else None
                    self.reader_phase='Подготовка к записи '+source.name
                    size=max(0,r['original_size'])+max(0,r['size']);reserve(size)
                    try:
                        start=time.monotonic()
                        if z:
                            if r['ordinal']<0 or r['ordinal']>=len(infos) or infos[r['ordinal']].filename!=r['member']:raise Blocked('Номер/имя исходной книги не совпадает с планом')
                            raw=read_payload(z,rawstream,infos[r['ordinal']])
                        else:raw=source.read_bytes()
                        self.perf['read_s']+=time.monotonic()-start;self.read_bytes+=(raw.size if isinstance(raw,PackedFB2) else len(raw))
                        future=pool.submit(prepare_worker,raw,json.loads(r['meta']),r['rawsha'],r['level'],r['size'],self.zip_level if r['path'].lower().endswith('.fb2.zip') else None,json.loads(r['payload_sizes'])[r['level']])
                        with cond:self.pending_count+=1
                        q.put(('prepared',(n,r,size,future)));self.input_count=q.qsize();del raw
                    except BaseException:release(size);raise
                if current is not None and stamp(current)!=current_stamp:raise Blocked('Исходный архив изменился во время записи: '+str(current))
            except Stop:pass
            except BaseException as e:q.put(('fatal',type(e).__name__+': '+str(e)))
            finally:
                if z:z.close()
                if rawstream:rawstream.close()
                self.reader_phase='Чтение для записи завершено';q.put(('done',None))
        self.say('Запись книг',0,total,'Параллельная подготовка FB2, один поток записи на HDD')
        with ProcessPoolExecutor(max_workers=self.workers,mp_context=multiprocessing.get_context('spawn')) as pool:
            feeder=threading.Thread(target=reader,args=(pool,),name='FB2 export reader',daemon=True);feeder.start()
            try:
                while True:
                    self.tick();start=time.monotonic()
                    try:tag,obj=q.get(timeout=.2)
                    except queue.Empty:
                        if pending_intents and time.monotonic()-last_batch>=2:self.commit_intents(intent,pending_intents);last_batch=time.monotonic()
                        self.perf['idle_s']+=time.monotonic()-start;self.emit_metrics();continue
                    self.input_count=q.qsize()
                    if tag=='done':
                        self.commit_intents(intent,pending_intents);break
                    if tag=='fatal':raise Blocked(obj)
                    n,r,size,future=obj;p=self.dst/safe_relative(r['path']);e=existing.get(r['uid'])
                    try:
                        if tag=='cached':
                            if not p.is_file() or p.stat().st_size!=e['size'] or hash_file(p,stop=self.stop)!=e['digest']:raise Blocked('Контрольная сумма существующего файла не совпадает: '+str(p))
                        else:
                            while not future.done():
                                self.tick();wait((future,),timeout=.2);self.emit_metrics()
                            self.tick()
                            try:prepared=future.result()
                            except BrokenProcessPool as ex:raise Blocked('Рабочий процесс аварийно завершился; уменьшите число процессов.') from ex
                            if 'error' in prepared:
                                # Only typed deterministic preparation mismatches may be deferred.
                                # Retain the plan row: verification must report it as pending.
                                if not e and prepared.get('local_retry'):
                                    self.commit_intents(intent,pending_intents)
                                    self.db.execute("UPDATE books SET status='retry',reason=? WHERE uid=?",(prepared['error'],r['uid']))
                                    self.db.execute('DELETE FROM reviewed WHERE uid=?',(r['uid'],));self.db.commit()
                                    self.deferred_count+=1
                                    if len(self.deferred)<100:self.deferred.append(dict(uid=r['uid'],source=r['source'],member=r['member'],reason=prepared['error']))
                                    self.last_error_detail=prepared['error'];self.say('Запись книг',n,total,'Отложена книга: '+r['member']);continue
                                raise Blocked(r['source']+'/'+r['member']+': '+prepared['error'])
                            out,digest=prepared['result']
                            if e and digest!=e['digest']:raise Blocked('Восстановленный файл не совпадает с ранее зарегистрированной SHA-256: '+str(p))
                            start=time.monotonic();free_now=shutil.disk_usage(self.dst).free
                            if free_now < self.reserve+alloc(len(out),c)+c*8:raise Blocked('Недостаточно свободного места с учётом резерва')
                            if existing_bytes+max(0,start_free-free_now)+alloc(len(out),c)+c*8>self.limit:raise Blocked('Достигнут лимит с учётом фактического расхода места')
                            if p.exists():raise Blocked('Конфликт с существующим файлом: '+str(p))
                            self.check_volume(True);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.parent/('.fb2sorter-'+r['uid'][:20]+'.tmp')
                            if tmp.is_symlink():raise Blocked('Небезопасный временный файл: '+str(tmp))
                            # The reserved temporary name belongs to this exact planned UID.
                            if tmp.exists():tmp.unlink()
                            try:
                                with tmp.open('xb') as f:f.write(out);f.flush();os.fsync(f.fileno())
                                if hash_file(tmp,stop=self.stop)!=digest:raise IOError('Ошибка проверки записанного файла')
                                i=dict(uid=r['uid'],path=r['path'],level=r['level'],size=len(out),digest=digest,rawsha=r['rawsha'])
                                pending_intents.append(i);self.save_intents(intent,pending_intents);self.check_volume(True)
                                if p.exists():raise Blocked('Конфликт имени: '+str(p))
                                if os.name=='nt':os.rename(tmp,p)
                                else:os.link(tmp,p);tmp.unlink()
                                self.sync_directory(p.parent)
                                if len(pending_intents)>=self.write_batch or time.monotonic()-last_batch>=2:
                                    self.commit_intents(intent,pending_intents);last_batch=time.monotonic()
                                written+=1;self.written_bytes+=len(out)
                            finally:
                                if tmp.exists():tmp.unlink()
                            self.perf['writer_s']+=time.monotonic()-start;del out,prepared
                        if n%20==0 or n==total:self.say('Запись книг',n,total,p.name);self.emit_metrics()
                    finally:
                        if future is not None:
                            with cond:self.pending_count=max(0,self.pending_count-1)
                        release(size)
            finally:
                cancel.set()
                with cond:cond.notify_all()
                feeder.join()
                while not q.empty():
                    tag,obj=q.get_nowait()
                    if tag=='prepared':obj[3].cancel()
                self.queue_bytes=self.queue_count=self.input_count=self.pending_count=0
        self.emit_metrics(True);self.say('Запись завершена',total,total,f'Новых файлов: {written:,}');return self.verify()
    def verify(self):
        from library_audit import audit
        result=audit(self.dst,self.db,self.state,self.tick,self.say,self.limit,self.reserve)
        self.current_verification=result
        self.emit_metrics(True)
        from checksum42 import write_checksums
        self.say('Контрольные суммы',0,0,'Экспорт ожидаемых SHA-256 из рабочей базы')
        write_checksums(self.db,self.state/'SHA256SUMS.txt',self.tick)
        from catalog41 import write_catalog
        self.say('Каталог TXT',0,0,'Формирование фактического дерева библиотеки')
        try:
            count,size=write_catalog(self.dst,self.state/('Library catalog.txt' if self.ui_language=='en' else 'Каталог библиотеки.txt'),self.tick,lang=self.ui_language)
            self.say('Каталог TXT',count,count,f'{count:,} книг · {size:,} байт')
        except Stop:raise
        except OSError as e:self.say('Каталог TXT',0,0,'Не удалось сформировать каталог: '+str(e))
        return result
    def report(self):
        if not self.db:return
        counts=[dict(r) for r in self.db.execute('SELECT status,reason,COUNT(*) books,SUM(size) bytes FROM books GROUP BY status,reason')]
        if self.run_info and self.run_info['status']=='completed':
            if any(r['status'] in ('error','retry') for r in counts) or self.db.execute("SELECT 1 FROM sources WHERE error<>'' OR complete=0 LIMIT 1").fetchone():
                self.run_info['status']='completed_with_issues'
        candidate_stats=error_candidates(self.db,self.state/'error_candidates.csv',self.current_verification)
        from run_report import write_run_summary
        if self.run_info:self.run_info['reports']='generating'
        write_run_summary(self,counts,candidate_stats)
        with (self.state/'Исчезнувшие и изменённые книги.txt').open('w',encoding='utf-8-sig') as f:
            f.write('Исторические экземпляры: сохранены без удаления. Отсутствие источника не означает доказанное удаление или цензуру.\n')
            for r in self.db.execute('SELECT b.source,b.member,e.path,h.event,h.detected FROM source_history h JOIN books b ON b.uid=h.uid JOIN exports e ON e.uid=h.uid ORDER BY b.source,b.member'):
                f.write(' | '.join(str(x) for x in r)+'\n')
        with (self.state/'books.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['UID','Исходный архив','FB2','ID Флибусты','Автор','Название','Жанры','Решение','Причина','Исходный размер','План','Уровень','Путь записи','Размер записи'])
            for r in self.db.execute('SELECT b.*,p.path pp,p.level pl,e.path ep,e.size es FROM books b LEFT JOIN plan p ON b.uid=p.uid LEFT JOIN exports e ON b.uid=e.uid ORDER BY b.source,b.ordinal'):
                m=json.loads(r['meta']);w.writerow([r['uid'],r['source'],r['member'],m.get('id',''),m.get('author',''),m.get('title',''),','.join(m.get('genres',[])),r['status'],r['reason'],r['size'],r['pp'],r['pl'],r['ep'],r['es']])
        with (self.state/'errors.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Архив','FB2','Причина','Размер']);w.writerows(tuple(r) for r in self.db.execute("SELECT source,member,reason,size FROM books WHERE status IN ('error','retry') ORDER BY source,ordinal"))
        with (self.state/'archives.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['Архив','Обработка завершена','Ошибка']);w.writerows(tuple(r) for r in self.db.execute('SELECT path,complete,error FROM sources'))
        with (self.state/'repairs.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['UID','Архив','FB2','Статус','Вид исправления','Детали'])
            for r in self.db.execute("SELECT uid,source,member,status,meta FROM books WHERE json_type(meta,'$._repair')='array'"):
                for event in json.loads(r['meta']).get('_repair',[]):w.writerow([r['uid'],r['source'],r['member'],r['status'],event.get('kind',''),json.dumps(event,ensure_ascii=False)])
        with (self.state/'review_warnings.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['UID','Архив','FB2','Предупреждение']);w.writerows(tuple(r) for r in self.db.execute('SELECT uid,source,member,reason FROM review_warnings'))
        (self.state/'summary.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2),encoding='utf-8')
        with (self.state/'Итог.txt').open('w',encoding='utf-8-sig') as f:
            f.write('FB2 Sorter '+RELEASE+' — отчёт рабочей базы\n')
            if self.run_info:f.write('Запуск: '+self.run_info['id']+' | '+self.run_info['status']+'\n')
            f.write('Отложено при записи: '+str(self.deferred_count)+'\nКомпактный отчёт: run_summary.json\n')
            f.write('Источник: '+str(self.src)+'\nНазначение: '+str(self.dst)+'\n\n')
            for r in counts:
                f.write(f"{r['status']} | {r['reason'] or '—'}: {r['books']:,} записей, {(r['bytes'] or 0)/GB:.6f} ГБ\n")
            f.write('\nПлан (последний успешно рассчитанный):\n')
            plan=self.state/'plan.json'
            if plan.exists():
                d=json.loads(plan.read_text(encoding='utf-8'));f.write('План текущего запуска: '+('да' if self.current_plan is not None else 'нет')+'\n');f.write(f"Книг: {d['books']:,} (из них ранее сохранённых, исключённых новым фильтром: {d.get('preserved_excluded',0):,})\nДубликатов: {d['duplicates']:,}\nДо оптимизации: {d['baseline']/GB:.6f} ГБ\nПосле: {d['estimated']/GB:.6f} ГБ\nРасчётная экономия оптимизации: {(d['baseline']-d['estimated'])/GB:.6f} ГБ\nПомещается: {'да' if d['feasible'] else 'нет'}\n")
                for level,n,sz in self.db.execute('SELECT level,COUNT(*),SUM(size) FROM plan GROUP BY level ORDER BY level'):
                    f.write(f"Профиль {level}: {n:,} книг, {sz/GB:.6f} ГБ\n")
            n,sz=self.db.execute('SELECT COUNT(*),COALESCE(SUM(size),0) FROM exports').fetchone();f.write(f"\nЗарегистрировано записанных файлов: {n:,}; логический объём: {sz/GB:.6f} ГБ\n")
            f.write('\nПовторная проверка v3.5 (включая новые книги):\n')
            for kind,status,n in self.db.execute('SELECT v.kind,b.status,COUNT(*) FROM reviewed v JOIN books b ON v.uid=b.uid GROUP BY v.kind,b.status'):
                f.write(f'{kind} / {status}: {n:,}\n')
            f.write(f"Книг с исправлением оформления/XML: {self.db.execute('SELECT COUNT(*) FROM books WHERE json_type(meta,?)=?',('$._repair','array')).fetchone()[0]:,}\n")
            if plan.exists():
                f.write(f"Зарегистрировано в плане: {d.get('existing_books',0):,}; ещё не зарегистрировано: {d.get('new_books',0):,}\n")
                f.write(f"План: {'модельный (не разрешает запись)' if d.get('hypothetical') else 'реальный'}; кластер: {d['cluster']:,} Б; бюджет {d['budget']/GB:.3f} ГБ; профиль {d.get('quality_profile','auto')}.\n")
                f.write(f"Нормализация: {d.get('normalization',{})}\n")
            f.write('\nПодробности: books.csv, duplicates.csv, archives.csv, repairs.csv, review_warnings.csv, normalization.csv, author_evidence.csv, performance.csv, disk_performance.csv (при запуске через GUI), verification.csv.\n')
        if self.ui_language=='en':
            from reports419 import english_reports
            english_reports(self.db,self.state,self.src,self.dst,VERSION)
        import html
        (self.state/'Итог.html').write_text('<!doctype html><meta charset="utf-8"><title>FB2 Sorter — отчёт</title><style>body{font:16px system-ui;margin:2em;line-height:1.6}pre{white-space:pre-wrap}</style><h1>FB2 Sorter — отчёт</h1><pre>'+html.escape((self.state/'Итог.txt').read_text(encoding='utf-8-sig'))+'</pre>',encoding='utf-8')

        if self.run_info:self.run_info['reports']='complete'
        write_run_summary(self,counts,candidate_stats)

    def run(self,mode='create'):
        import uuid
        self.run_info=dict(id=uuid.uuid4().hex,mode=mode,started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z'),status='running',reports='pending')
        self.current_plan=None;self.current_verification=None;self.deferred=[];self.deferred_count=0
        self.analysis_mode=(mode in ('analyze','replan'))
        if not self.analysis_mode:
            if mode=='create' and (self.dst==Path(self.dst.anchor) or self.dst.is_mount()):raise Blocked('Выберите отдельную пустую папку, не корень накопителя. / Choose a separate empty folder, not the drive root.')
            self.volume_id=volume_identity(self.dst)
        self.state.mkdir(parents=True,exist_ok=True)
        with (self.state/'project.lock').open('a+b') as lock:
            lock.seek(0,2)
            if lock.tell()==0:lock.write(b'0');lock.flush()
            lock.seek(0)
            try:
                if os.name=='nt':
                    import msvcrt;msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl;fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError:raise Blocked('Этот проект уже открыт в другом процессе.')
            opened=False
            try:
                self.open(mode);opened=True
                from run_report import write_run_marker
                write_run_marker(self)
                if mode=='verify':
                    self.recover_intent();result=self.verify();self.run_info['status']='completed_with_issues' if result['issues'] else 'completed';return result
                if self.analysis_mode and (self.state/'intent.json').exists():raise Blocked('Сначала восстановите незавершённую запись в режиме создания, обновления или проверки.')
                if mode=='replan':
                    if self.db.execute("SELECT 1 FROM sources WHERE complete=0 OR error<>'' LIMIT 1").fetchone() or self.db.execute("SELECT 1 FROM books WHERE status='retry' LIMIT 1").fetchone():raise Blocked('База требует анализа изменённых или непроверенных записей. Выберите «Только анализ».')
                    result=self.choose(analysis_only=True);self.run_info['status']='completed' if result['feasible'] else 'completed_with_issues';return result
                if mode!='analyze':self.recover_intent()
                self.scan();stat=self.choose(analysis_only=mode=='analyze')
                if mode=='analyze':
                    self.run_info['status']='completed' if stat['feasible'] else 'completed_with_issues';return stat
                result=self.export(stat);self.run_info['status']='completed_with_issues' if result['issues'] else 'completed';return dict(plan=stat,verification=result)
            except BaseException as exc:
                self.run_info['status']='stopped' if isinstance(exc,Stop) else 'blocked' if isinstance(exc,Blocked) else 'failed'
                self.run_info['error']=str(exc);raise
            finally:
                if self.db:
                    try:
                        self.run_info['finished_at']=time.strftime('%Y-%m-%dT%H:%M:%S%z')
                        if opened:
                            primary_error=sys.exc_info()[0] is not None
                            try:self.report()
                            except Exception as report_error:
                                self.run_info['reports']='failed'
                                self.run_info['report_error']=str(report_error)
                                with contextlib.suppress(Exception):
                                    from run_report import write_run_summary
                                    counts=[dict(r) for r in self.db.execute('SELECT status,reason,COUNT(*) books,SUM(size) bytes FROM books GROUP BY status,reason')]
                                    write_run_summary(self,counts,None)
                                if not primary_error:raise
                    finally:self.db.close();self.db=None
                # The OS releases the project lock when the file is closed.
