import unittest
from performance44 import budget,MANUAL,NAMES
from test_v40 import V40,book

class Budgets(unittest.TestCase):
    def test_small(self):
        b=budget(hardware_info=(2,2048,1536));self.assertEqual((b.workers,b.mib),(1,128))
    def test_user_pc(self):
        b=budget(hardware_info=(16,32768,28000));self.assertEqual((b.workers,b.mib),(14,8192))
    def test_large(self):
        b=budget(hardware_info=(128,131072,120000));self.assertEqual((b.workers,b.mib),(61,32768))
    def test_pressure(self):
        for p in NAMES:
            b=budget(p,61,32768,hardware_info=(16,32768,100));self.assertEqual((b.workers,b.mib),(1,32))
    def test_manual(self):
        b=budget(MANUAL,2,256,hardware_info=(16,32768,28000));self.assertEqual((b.workers,b.mib),(2,256))

class SmallIntegration(V40):
    def test_small_buffer(self):
        self.archive([('1.fb2',book())]);e=self.e(buffer_mib=128);self.assertEqual(e.buffer_max,128*1024**2);r=e.run();self.assertEqual(r['verification']['issues'],0)
