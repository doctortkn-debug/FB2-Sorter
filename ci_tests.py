"""Run each unittest module in an isolated process (Tkinter cleanup safety)."""
import pathlib
import subprocess
import sys

if __name__ == '__main__':
    modules = sorted(pathlib.Path(__file__).resolve().parent.glob('test_*.py'))
    if not modules:
        raise SystemExit('No test modules found')
    failures = []
    for module in modules:
        print(f'=== {module.stem} ===', flush=True)
        result = subprocess.run([sys.executable, '-m', 'unittest', module.stem], cwd=module.parent)
        if result.returncode:
            failures.append(module.stem)
    print(f'{len(modules)-len(failures)}/{len(modules)} modules passed; failures: {failures}')
    raise SystemExit(bool(failures))
