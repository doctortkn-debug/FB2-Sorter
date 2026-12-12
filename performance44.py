"""Conservative hardware-based pool and queue budgets (MiB)."""
import os
from dataclasses import dataclass
try:
    import psutil
except ImportError:
    psutil = None

PROFILES = {
    'Минимальный': (1, 128, '1–2 потока, 2–4 ГиБ RAM; минимальная очередь'),
    'Экономичный': (3, 512, '2–4 потока, 4–8 ГиБ RAM'),
    'Стандартный': (7, 2048, '4–8 потоков, 8–16 ГиБ RAM'),
    'Высокий': (14, 8192, '8–16 потоков, 16–32 ГиБ RAM'),
    'Рабочая станция': (61, 32768, '16+ потоков, 64+ ГиБ RAM'),
}
AUTO = 'Автоматический'
MANUAL = 'Ручной'
NAMES = (AUTO, *PROFILES, MANUAL)
@dataclass(frozen=True)
class Budget:
    workers: int
    mib: int
    profile: str

def hardware():
    cpu = os.cpu_count() or 1
    if psutil:
        try:
            cpu = min(cpu, len(psutil.Process().cpu_affinity()))
        except (AttributeError, OSError, psutil.Error):
            pass
        vm = psutil.virtual_memory()
        return max(1,cpu), vm.total//1048576, vm.available//1048576
    return max(1,cpu), 2048, 1024

def budget(profile=AUTO, workers=1, mib=128, *, hardware_info=None):
    cpu,total,available = hardware_info or hardware()
    cpu,total,available = max(1,cpu),max(1,total),max(0,available)
    chosen = profile
    if profile == AUTO:
        if cpu <= 2 or total < 4096: chosen = 'Минимальный'
        elif cpu <= 4 or total < 8192: chosen = 'Экономичный'
        elif cpu <= 8 or total < 16384: chosen = 'Стандартный'
        elif cpu <= 16 or total < 65536: chosen = 'Высокий'
        else: chosen = 'Рабочая станция'
    if chosen != MANUAL:
        workers,mib,_ = PROFILES[chosen]
    reserve = min(8192,total//4)
    usable = max(0,available-reserve)
    # Workers can consume much more than the serialized queue; this is a heuristic, not a RAM limit.
    workers = max(1,min(61,int(workers),max(1,cpu-1),max(1,usable//512)))
    mib = max(32,min(32768,int(mib),max(32,usable//2)))
    return Budget(workers,mib,chosen)
