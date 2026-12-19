"""Numbers sent to speech must preserve value and pronounce Uzbek endings."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uzmax_server'))
original_cwd=Path.cwd()
import main as server
os.chdir(original_cwd)


class SpeechNumberTests(unittest.TestCase):
    def test_room_floor_and_queue_ordinals_keep_case_endings(self):
        cases={
            '3-qavatga chiqing. 305-xonaga boring.':'uchinchi qavatga chiqing. uch yuz beshinchi xonaga boring.',
            '1-qavatda, 100-xonaning yonida.':'birinchi qavatda, yuzinchi xonaning yonida.',
            '50-navbat va 150-xona.':'elliginchi navbat va yuz elliginchi xona.',
            '2-qavatdan, 5-navbatni chaqiring.':'ikkinchi qavatdan, beshinchi navbatni chaqiring.',
        }
        for text,expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(server.tts_readable_text(text),expected)

    def test_other_languages_remain_unchanged(self):
        for lang in ('ru-RU','en-US'):
            self.assertEqual(server.tts_readable_text('Room 305, floor 3.',lang),'Room 305, floor 3.')

    def test_phone_groups_preserve_all_digits_and_emergency_number_keeps_its_case(self):
        cases={
            'Telefon: +998 94 866 70 00.':"Telefon: plyus to'qqiz yuz to'qson sakkiz, to'qson to'rt, sakkiz yuz oltmish olti, yetmish, nol nol.",
            'Tel: 94 866 70 00.':"Tel: to'qson to'rt, sakkiz yuz oltmish olti, yetmish, nol nol.",
            'Telefon: +998901030001.':"Telefon: plyus to'qqiz yuz to'qson sakkiz, to'qson, yuz uch, nol nol, nol bir.",
            '103 ga qo‘ng‘iroq qiling.':'bir nol uchga qo‘ng‘iroq qiling.',
            'Tez yordam raqami 103.':'Tez yordam raqami bir nol uch.',
            '103-xonaga boring.':'yuz uchinchi xonaga boring.',
        }
        for text,expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(server.tts_readable_text(text),expected)

    def test_instructions_are_read_as_steps_and_decimal_values_are_not_changed(self):
        cases={
            '1. To‘g‘ri yuring.\n2. Chapga buriling.':'birinchi qadam. To‘g‘ri yuring.\nikkinchi qadam. Chapga buriling.',
            'Harorat 36.05 C.':"Harorat o'ttiz olti butun yuzdan besh daraja.",
            'Harorat 36,6 °C.':"Harorat o'ttiz olti butun o'ndan olti daraja.",
            'Harorat 37 °C.':"Harorat o'ttiz yetti daraja.",
            '5–10 daqiqa kuting.':"beshdan o'n daqiqagacha kuting.",
            '103 raqamiga qo‘ng‘iroq qiling.':'bir nol uch raqamiga qo‘ng‘iroq qiling.',
        }
        for text,expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(server.tts_readable_text(text),expected)
