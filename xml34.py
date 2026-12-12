"""Bounded lexical XML repairs. Never use a recovery parser that discards text.
Only explicit, locally interpretable defects are repaired. Original FB2 remains untouched.
"""
import codecs, html.entities, re
from lxml import etree as ET

PROTECTED=re.compile(r'<!\[CDATA\[.*?\]\]>|<!--.*?-->|<\?.*?\?>', re.S)
# Match complete XML markup, including quoted attribute values. A raw '<' outside
# markup cannot introduce a tag if followed by whitespace, a digit or punctuation.
TOKEN=re.compile(r'<!\[CDATA\[.*?\]\]>|<!--.*?-->|<\?.*?\?>|</?[A-Za-z_\u0080-\uffff][\w.:-]*(?:\s+[\w.:-]+\s*=\s*(?:"[^"]*"|\'[^\']*\'))*\s*/?>', re.S)
ENTITY=re.compile(r'&([A-Za-z][A-Za-z0-9]+);')
BARE=re.compile(r'&(?!#(?:[0-9]+|x[0-9A-Fa-f]+);|[A-Za-z_:][\w.:-]*;)')
C0=re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')
INVALID_LT=re.compile(r'<(?=[\s0-9.,;:!?=+\-]|$)')
XML_ENTITIES={'amp','lt','gt','quot','apos'}


def decode(raw):
    if raw.startswith((codecs.BOM_UTF32_LE,codecs.BOM_UTF32_BE)):enc='utf-32'
    elif raw.startswith((codecs.BOM_UTF16_LE,codecs.BOM_UTF16_BE)):enc='utf-16'
    elif raw.startswith(codecs.BOM_UTF8):enc='utf-8-sig'
    else:
        m=re.search(br'<\?xml[^>]*\bencoding\s*=\s*[\"\']([^\"\']+)',raw[:512],re.I)
        enc=m.group(1).decode('ascii') if m else 'utf-8'
    return raw.decode(enc,'strict'),enc


def repair_extended(raw,parse):
    s,enc=decode(raw)
    if '<!DOCTYPE' in s.upper() or '<!ENTITY' in s.upper():raise ValueError('DTD запрещён')
    events=[]
    def add(kind,n):
        if n:events.append({'kind':kind,'count':n})
    def entities(v):
        n=0
        def repl(m):
            nonlocal n
            a=m.group(1)
            if a in XML_ENTITIES or a not in html.entities.name2codepoint:return m.group()
            n+=1;return '&#'+str(html.entities.name2codepoint[a])+';'
        v=ENTITY.sub(repl,v);add('xml_html_entity',n)
        v,n=BARE.subn('&amp;',v);add('xml_amp',n)
        return v
    def data(v):
        # Literal '<' is preserved as a character. Do not reinterpret unknown
        # names, broken tags, declarations, or ambiguous attribute syntax.
        v,n=INVALID_LT.subn('&lt;',v);add('xml_literal_lt',n)
        # XML 1.0 cannot contain C0 controls. Preserve their identities as
        # visible control pictures instead of deleting arbitrary characters.
        v,n=C0.subn(lambda m:chr(0x2400+ord(m.group())),v);add('xml_control_picture',n)
        return entities(v)
    out=[];last=0
    for m in TOKEN.finditer(s):
        out.append(data(s[last:m.start()]));t=m.group()
        if not t.startswith(('<!--','<![CDATA[','<?')):
            # Quote-delimited attribute data can contain known entities too.
            t=re.sub(r'"[^"]*"|\'[^\']*\'',lambda a:a.group()[0]+entities(a.group()[1:-1].replace('<','&lt;'))+a.group()[-1],t)
        out.append(t);last=m.end()
    out.append(data(s[last:]));fixed=''.join(out)
    # The XLink namespace has a fixed standard URI. Only bind a missing
    # xlink prefix on href attributes; never repair arbitrary namespace guesses.
    if 'xlink:href=' in fixed and not re.search(r'xmlns:xlink\s*=',fixed):
        fixed,n=re.subn(r'(<(?:[\w.-]+:)?FictionBook)(?=\s|>)',r'\1 xmlns:xlink="http://www.w3.org/1999/xlink"',fixed,count=1);add('xml_xlink_namespace',n)
    if not events:raise ValueError('Дополнительное однозначное исправление XML не найдено')
    result=fixed.encode(enc,'strict');parse(result)
    # Require a real end-of-document marker. No synthetic ending is added.
    if not re.search(r'</(?:[\w.-]+:)?FictionBook\s*>\s*(?:<!--.*?-->\s*)?$',fixed,re.S):raise ValueError('Не удалось подтвердить конец FB2')
    return result,events
