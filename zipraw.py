"""Read compressed ZIP payload sequentially; decompress/check CRC in worker processes.
Use public ZipFile.read for unsupported methods or unusual headers.
"""
from dataclasses import dataclass
import struct, zipfile, zlib

HEADER=struct.Struct('<4s5H3I2H')
@dataclass(frozen=True)
class PackedFB2:
    payload: bytes
    method: int
    size: int
    crc: int


def read_payload(z,stream,info):
    if info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) or info.flag_bits & (1|32|64|8192):
        return z.read(info)
    stream.seek(info.header_offset)
    h=stream.read(HEADER.size)
    if len(h)!=HEADER.size:return z.read(info)
    sig,version,flags,method,tm,dt,crc,comp,raw,namelen,extralen=HEADER.unpack(h)
    if sig!=b'PK\x03\x04' or method!=info.compress_type or flags!=info.flag_bits:return z.read(info)
    name=stream.read(namelen)
    try:decoded=name.decode('utf-8' if flags&2048 else (getattr(z,'metadata_encoding',None) or 'cp437'))
    except UnicodeError:return z.read(info)
    if decoded!=info.orig_filename:return z.read(info)
    start=info.header_offset+HEADER.size+namelen+extralen
    bound=getattr(info,'_end_offset',None)
    if bound is None:bound=z.start_dir
    if start+info.compress_size>bound:return z.read(info)
    stream.seek(start);data=stream.read(info.compress_size)
    if len(data)!=info.compress_size:raise zipfile.BadZipFile('Неполные сжатые данные ZIP: '+info.filename)
    return PackedFB2(data,method,info.file_size,info.CRC)


def unpack_payload(raw):
    if not isinstance(raw,PackedFB2):return raw
    if raw.method==zipfile.ZIP_STORED:out=raw.payload
    elif raw.method==zipfile.ZIP_DEFLATED:
        d=zlib.decompressobj(-15);out=d.decompress(raw.payload,raw.size+1)
        if not d.eof or d.unconsumed_tail or d.unused_data:raise zipfile.BadZipFile('Неполный или неоднозначный поток DEFLATE')
    else:raise zipfile.BadZipFile('Неподдерживаемый метод ZIP')
    if len(out)!=raw.size or zlib.crc32(out)&0xffffffff!=raw.crc:raise zipfile.BadZipFile('Размер или CRC32 исходного FB2 не совпадает')
    return out
