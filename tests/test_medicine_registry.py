import tempfile
import unittest
from pathlib import Path
import sys
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uzmax_server'))
from agent.medicine_registry import MedicineRegistry, API_URL


class RegistryTests(unittest.TestCase):
    def test_name_only_search_product_strength_and_prescription_from_registry(self):
        calls = []
        class Response:
            def raise_for_status(self): pass
            def json(self):
                return dict(count=1, next=None, results=[dict(id=12, trade_name='Example', dose='500 мг', spread_kind_name='По рецепту')])
        def fetch(url, **kwargs):
            calls.append((url, kwargs)); return Response()
        with tempfile.TemporaryDirectory() as directory:
            registry = MedicineRegistry(directory, fetch=fetch)
            data = registry.search('paracetamol')
            self.assertEqual(calls[0][0], API_URL)
            self.assertEqual(calls[0][1]['params'], {'search': 'парацетамол', 'page': 1})
            self.assertEqual(data['results'][0]['prescription_status'], 'По рецепту')
            self.assertEqual(data['results'][0]['strength'], '500 мг')
            self.assertNotIn('dose', data['results'][0])
            registry.search('paracetamol')
            self.assertEqual(len(calls), 1)
            registry.ttl = -1
            registry.fetch = lambda *a, **k: (_ for _ in ()).throw(requests.Timeout())
            stale = registry.search('paracetamol')
            self.assertTrue(stale['stale']); self.assertEqual(stale['fetched_at'], data['fetched_at'])

    def test_failure_does_not_fabricate_registry_or_prescription(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = MedicineRegistry(directory, fetch=lambda *a, **k: (_ for _ in ()).throw(requests.Timeout()))
            self.assertFalse(registry.search('unknown')['ok'])
            self.assertEqual(registry.normalize({})['prescription_status'], 'Reyestrda ko‘rsatilmagan')
            with self.assertRaises(ValueError): registry.search('x'*81)
            with self.assertRaises(ValueError): registry.search('', -1)
