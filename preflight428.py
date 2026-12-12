"""Read-only dependency and local resource check; no library access."""
import importlib
import importlib.metadata
import json
from pathlib import Path
import struct
import sys

REQUIRED = {'PIL':'Pillow','lxml':'lxml','psutil':'psutil','pypdfium2':'pypdfium2','reportlab':'reportlab','tkinter':None}

def check():
    errors=[]
    for module, package in REQUIRED.items():
        try:
            importlib.import_module(module)
            print(f'{module}: {importlib.metadata.version(package) if package else "OK"}')
        except Exception as exc:
            errors.append(f'{module}: {exc}')
    for name in ('locale_en.json','catalog.json','bibliographic_rules.json'):
        try:
            with Path(__file__).with_name(name).open(encoding='utf-8') as f: json.load(f)
        except Exception as exc: errors.append(f'{name}: {exc}')
    if struct.calcsize('P') != 8: errors.append('64-bit Python required')
    for error in errors: print(error, file=sys.stderr)
    return not errors

if __name__ == '__main__':
    print(sys.version)
    sys.exit(0 if check() else 1)
