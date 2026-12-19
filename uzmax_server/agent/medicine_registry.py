"""Bounded, read-only search of Uzbekistan's public medicine registry.

Only a medicine name is sent upstream, never a patient record or chat history.
Cached pages retain their timestamp and are explicitly marked stale on failure.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
import time

import requests

API_URL = 'https://back.uzpharm-control.uz/api/v1/drug-registration-certificates/'
SOURCE_URL = 'https://uzpharm-control.uz/registry/drugs'
ALIASES = {
    'paracetamol': 'парацетамол', 'paratsetamol': 'парацетамол',
    'parasetamol': 'парацетамол', 'ibuprofen': 'ибупрофен',
    'cetirizine': 'цетиризин', 'setirizin': 'цетиризин',
    'aspirin': 'аспирин', 'amoksitsillin': 'амоксициллин',
}


class MedicineRegistry:
    def __init__(self, cache_dir, fetch=None, ttl=3600):
        self.cache_dir = Path(cache_dir)
        self.fetch = fetch or requests.get
        self.ttl = ttl
        self.lock = threading.Lock()

    def search(self, query='', page=1):
        query = str(query or '').strip()
        if len(query) > 80 or any(ord(char) < 32 for char in query):
            raise ValueError('Dori nomi 80 belgidan oshmasin.')
        page = int(page)
        if not 1 <= page <= 10000:
            raise ValueError('Sahifa raqami noto‘g‘ri.')
        term = ALIASES.get(query.lower(), query)
        key = hashlib.sha256(f'{term}|{page}'.encode()).hexdigest()
        cache_file = self.cache_dir / (key + '.json')
        with self.lock:
            try:
                cached = json.loads(cache_file.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                cached = None
            if cached and time.time() - cache_file.stat().st_mtime < self.ttl:
                return {**cached, 'cached': True, 'stale': False}
            try:
                response = self.fetch(API_URL, params={'search': term, 'page': page}, timeout=(3, 9))
                response.raise_for_status()
                data = response.json()
                if not isinstance(data.get('results'), list) or not isinstance(data.get('count'), int):
                    raise ValueError('Reyestr javobi noto‘g‘ri.')
                result = {
                    'ok': True, 'query': query, 'search_term': term, 'count': data['count'],
                    'page': page, 'has_next': bool(data.get('next')), 'has_previous': page > 1,
                    'source_url': SOURCE_URL, 'fetched_at': datetime.now(timezone.utc).isoformat(),
                    'cached': False, 'stale': False,
                    'notice': 'Reyestr yozuvi — shaxsiy tavsiya yoki dorixonada mavjudlik kafolati emas. Kuch — mahsulot tarkibi, qabul qilish dozasi emas.',
                    'results': [self.normalize(item) for item in data['results'][:100]],
                }
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temporary = cache_file.with_suffix('.partial')
                temporary.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
                temporary.replace(cache_file)
                return result
            except (requests.RequestException, ValueError, OSError):
                if cached:
                    return {**cached, 'cached': True, 'stale': True,
                            'offline_notice': 'Rasmiy reyestr hozir ochilmadi. Avval saqlangan shu sahifa ko‘rsatilmoqda; holat o‘zgargan bo‘lishi mumkin.'}
                return {'ok': False, 'results': [], 'count': 0, 'page': page, 'source_url': SOURCE_URL,
                        'message': 'Rasmiy reyestrga hozir ulanib bo‘lmadi. Internetni tekshiring yoki rasmiy saytdan qidiring.'}

    @staticmethod
    def normalize(item):
        record_id = item.get('id')
        return {
            'id': record_id, 'name': item.get('trade_name') or 'Nomi ko‘rsatilmagan',
            'inn': item.get('inn') or '', 'form': item.get('medicine_form') or '',
            'strength': item.get('dose') or '', 'manufacturer': item.get('producer') or '',
            'country': item.get('country') or '',
            'prescription_status': item.get('spread_kind_name') or 'Reyestrda ko‘rsatilmagan',
            'active': item.get('is_active'), 'expires': item.get('certificate_expiry_date'),
            'certificate': item.get('certificate_number') or '',
            'source_url': f'{SOURCE_URL}/{record_id}' if isinstance(record_id, int) else SOURCE_URL,
        }
