"""Deterministic, conservative FB2 repair. No changes to source files."""
import base64, collections, hashlib, io, re, copy, codecs
from lxml import etree as ET
from PIL import Image, UnidentifiedImageError
from xml34 import repair_extended
from xml35 import repair_legacy

XL='{http://www.w3.org/1999/xlink}href'
XML_ID='{http://www.w3.org/XML/1998/namespace}id'

def local(e):return ET.QName(e).localname if isinstance(e.tag,str) else ''
def parse(raw):
    p=ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False,huge_tree=True,remove_blank_text=False,strip_cdata=False,collect_ids=False)
    t=ET.fromstring(raw,p)
    if local(t)!='FictionBook' or t.getroottree().docinfo.doctype or not any(local(x)=='body' for x in t):raise ValueError('Некорректный FB2 / DTD / нет body')
    return t

def drop(e):
    """Preserve every surrounding text character, including mixed-content tails."""
    p=e.getparent()
    if p is None:raise ValueError('Невозможно удалить корень XML')
    if e.tail:
        prev=e.getprevious()
        if prev is None:p.text=(p.text or '')+e.tail
        else:prev.tail=(prev.tail or '')+e.tail
    p.remove(e)

def blank_cover(e):
    return local(e)=='coverpage' and len(e)==0 and not (e.text or '').strip() and not e.attrib

def structural_digest(t):
    """Full non-image tree, including metadata, captions, notes, order and formatting.
    Ignore direct-root binary payloads (verified separately) and empty cover containers.
    Image elements with textual children or other structure must not be removed.
    """
    x=copy.deepcopy(t)
    for e in list(x.iter()):
        if local(e)=='image' and len(e)==0 and not (e.text or '').strip():drop(e)
    for e in list(x):
        if local(e)=='binary':drop(e)
    for e in list(x.iter()):
        if blank_cover(e):drop(e)
    h=hashlib.sha256()
    def walk(e):
        for value in (str(e.tag),repr(sorted(e.attrib.items())),e.text or '',e.tail or ''):
            h.update(value.encode('utf-8'));h.update(b'\0')
        for y in e:walk(y)
        h.update(b'\xff')
    walk(x);return h.hexdigest()

# No recovery parser that silently drops text. Escape only literal bare ampersands
# in XML character data or quoted attributes; leave CDATA, comments, PI untouched.
_PROTECTED=re.compile(r'<!\[CDATA\[.*?\]\]>|<!--.*?-->|<\?.*?\?>',re.S)
_BARE_AMP=re.compile(r'&(?!#(?:[0-9]+|x[0-9A-Fa-f]+);|[A-Za-z_:][\w.:-]*;)')
def repair_xml(raw):
    if b'<!DOCTYPE' in raw.upper():raise ValueError('DTD запрещён')
    if raw.startswith((codecs.BOM_UTF32_LE,codecs.BOM_UTF32_BE)):enc='utf-32'
    elif raw.startswith((codecs.BOM_UTF16_LE,codecs.BOM_UTF16_BE)):enc='utf-16'
    elif raw.startswith(codecs.BOM_UTF8):enc='utf-8-sig'
    else:
        m=re.search(br'<\?xml[^>]*\bencoding\s*=\s*[\"\']([^\"\']+)',raw[:512],re.I)
        enc=m.group(1).decode('ascii') if m else 'utf-8'
    s=raw.decode(enc,errors='strict')
    if '<!DOCTYPE' in s.upper():raise ValueError('DTD запрещён')
    # No tag/attribute names are corrected, no character is removed.
    pieces=[];last=0;n=0
    for m in _PROTECTED.finditer(s):
        part,k=_BARE_AMP.subn('&amp;',s[last:m.start()]);n+=k;pieces.extend((part,m.group()));last=m.end()
    part,k=_BARE_AMP.subn('&amp;',s[last:]);n+=k;pieces.append(part)
    if not n:raise ValueError('Безопасное исправление XML не найдено')
    fixed=''.join(pieces).encode(enc,errors='strict')
    parse(fixed)
    return fixed,n

def decode_binary(s):
    compact=''.join((s or '').split())
    try:return base64.b64decode(compact,validate=True),False
    except (ValueError,base64.binascii.Error):
        bare=compact.rstrip('=')
        if not re.fullmatch(r'[A-Za-z0-9+/]*',bare) or len(bare)%4==1:raise
        padded=bare+'='*((-len(bare))%4)
        return base64.b64decode(padded,validate=True),True

# Bounded per-process cache: avoids repeated decodes/validation of common covers.
_VALID=collections.OrderedDict()
_FORMATS={'image/jpeg','image/jpg','image/png','image/gif','image/bmp','image/x-ms-bmp','image/tiff','image/webp','image/x-icon','image/vnd.microsoft.icon'}
def image_valid(data,typ):
    typ=(typ or '').lower().split(';')[0].strip()
    if not data:return False
    k=(hashlib.sha256(data).digest(),typ)
    if k in _VALID:_VALID.move_to_end(k);return _VALID[k]
    ok=True
    if typ=='image/svg+xml':
        try:
            t=ET.fromstring(data,ET.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,recover=False))
            ok=local(t)=='svg' and not t.getroottree().docinfo.doctype
        except (ET.XMLSyntaxError,ValueError):ok=False
    else:
        try:
            with Image.open(io.BytesIO(data)) as im:
                # Do not discard otherwise valid huge pictures simply because of a resource limit.
                if im.width*im.height<=64_000_000:
                    im.verify()
                    with Image.open(io.BytesIO(data)) as decoded:decoded.load()
        except Image.DecompressionBombError:ok=True
        except UnidentifiedImageError:ok=typ not in _FORMATS # unknown formats retained, not silently lost
        except (OSError,ValueError,SyntaxError,OverflowError):ok=False
    _VALID[k]=ok
    if len(_VALID)>4096:_VALID.popitem(last=False)
    return ok

def repair_fb2(raw,t=None):
    """Return (new bytes, events). No loss of any non-image XML content is permitted.
    The only XML syntax recovery is literal ampersand escaping; no guessing tags.
    """
    original=raw;events=[]
    if t is None:
        try:t=parse(raw)
        except (ET.XMLSyntaxError,ValueError) as original_error:
            try:raw,n=repair_xml(raw);t=parse(raw);events.append({'kind':'xml_amp','count':n})
            except (ValueError,UnicodeError,LookupError,ET.XMLSyntaxError):
                try:raw,new_events=repair_extended(original,parse);t=parse(raw);events.extend(new_events)
                except (ValueError,UnicodeError,LookupError,ET.XMLSyntaxError):
                    try:raw,new_events=repair_legacy(original,parse);t=parse(raw);events.extend(new_events)
                    except (ValueError,UnicodeError,LookupError,ET.XMLSyntaxError):raise original_error
    binaries=[e for e in t if local(e)=='binary']
    images=[e for e in t.iter() if local(e)=='image']
    refs={e.get(XL,e.get('href',''))[1:] for e in images if e.get(XL,e.get('href','')).startswith('#')}
    by_id=collections.defaultdict(list)
    all_ids={e.get('id','') for e in binaries}
    # Determine changes without touching the tree. Unknown non-image objects are protected.
    retained=[];removed=[];ambiguous=set();rename=[];datafix=[]
    for i,b in enumerate(binaries):
        ident=b.get('id','');typ=b.get('content-type','');is_image=typ.lower().startswith('image/') or ident in refs
        if len(b):raise ValueError('Встроенный файл имеет вложенную XML-разметку')
        try:data,fix=decode_binary(b.text)
        except (ValueError,base64.binascii.Error):
            if not is_image:raise ValueError('Повреждён встроенный файл неизвестного типа')
            removed.append((b,ident,'base64'));continue
        if is_image and not image_valid(data,typ):removed.append((b,ident,'decode'));continue
        if not is_image and (not ident or fix):raise ValueError('Некорректный встроенный объект неизвестного типа')
        if fix:datafix.append((b,data,ident))
        retained.append((i,b,ident,typ,data,is_image));by_id[ident].append((i,b,ident,typ,data,is_image))
    for ident,group in by_id.items():
        if ident and len(group)==1:continue
        if not all(x[5] for x in group):raise ValueError('Конфликт ID встроенных объектов неизвестного типа')
        # Identical images can safely share one ID. For different payloads never guess which a link meant.
        if ident and len({(x[3],hashlib.sha256(x[4]).digest()) for x in group})==1:
            removed.extend((x[1],ident,'duplicate_identical') for x in group[1:]);continue
        if ident:ambiguous.add(ident)
        for i,b,_,typ,data,_ in group:
            new='fb2-repair-'+hashlib.sha256(data).hexdigest()[:16]+'-'+str(i)
            while new in all_ids:new+='x'
            all_ids.add(new);rename.append((b,ident,new))
    # Remove only ambiguous/missing image references, never a text-bearing element.
    removed_e={b for b,_,_ in removed};renamed={b:new for b,_,new in rename}
    surviving={renamed.get(b,ident) for _,b,ident,_,_,_ in retained if b not in removed_e}
    drop_refs=[];fix_refs=[]
    for e in images:
        href=e.get(XL,e.get('href',''))
        if not href or href.startswith('#') and (href[1:] in ambiguous or href[1:] not in surviving):
            if len(e) or (e.text or '').strip():raise ValueError('Повреждённое изображение содержит текст; автоматическое удаление запрещено')
            drop_refs.append((e,href))
        elif href.startswith('#') and XL not in e.attrib and 'href' in e.attrib:fix_refs.append((e,href))
    if not (removed or rename or datafix or drop_refs or fix_refs):return raw,events
    before=structural_digest(t)
    # Ensure a previously valid binary is unchanged except for permitted ID/padding repair.
    for b,data,ident in datafix:
        if b not in removed_e:b.text=base64.b64encode(data).decode('ascii');events.append({'kind':'base64_fixed','id':ident})
    for b,ident,new in rename:
        b.set('id',new);events.append({'kind':'image_id_fixed','id':ident,'new':new})
    for b,ident,why in removed:
        drop(b);events.append({'kind':'binary_removed','id':ident,'reason':why})
    for e,href in fix_refs:
        e.attrib.pop('href');e.set(XL,href);events.append({'kind':'image_ref_fixed','id':href})
    for e,href in drop_refs:
        parent=e.getparent();drop(e);events.append({'kind':'image_ref_removed','id':href,'reason':'ambiguous' if href[1:] in ambiguous else 'missing'})
        if blank_cover(parent):drop(parent)
    out=ET.tostring(t,encoding='UTF-8',xml_declaration=True,pretty_print=False)
    check=parse(out)
    if structural_digest(check)!=before:raise ValueError('Проверка сохранности текста и разметки после восстановления не пройдена')
    # Exact binary contents of all surviving items, ignoring whitespace in base64.
    expected={renamed.get(b,ident):hashlib.sha256(data).digest() for _,b,ident,_,data,_ in retained if b not in removed_e}
    actual={b.get('id',''):hashlib.sha256(base64.b64decode(''.join((b.text or '').split()),validate=True)).digest() for b in check if local(b)=='binary'}
    if actual!=expected:raise ValueError('Проверка сохранности исправных встроенных файлов не пройдена')
    return out,events
