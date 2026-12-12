import tempfile,unittest
from pathlib import Path
from benchmark412 import benchmark
class Benchmark(unittest.TestCase):
    def test_success(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);sentinel=p/'keep';sentinel.write_bytes(b'keep')
            r=benchmark(p,1,0);self.assertTrue(r['sha256_ok']);self.assertEqual(r['bytes'],1048576);self.assertEqual(list(p.iterdir()),[sentinel]);self.assertEqual(sentinel.read_bytes(),b'keep')
    def test_cancel(self):
        with tempfile.TemporaryDirectory() as d:
            calls=0
            def tick():
                nonlocal calls
                calls+=1
                if calls>2:raise RuntimeError('cancel')
            with self.assertRaises(RuntimeError):benchmark(d,4,0,tick)
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_reserve(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):benchmark(d,1,10**30)
            self.assertEqual(list(Path(d).iterdir()),[])
