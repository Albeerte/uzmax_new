import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uzmax_server'))
from agent.contextual_rag import ContextualRag
from agent.hospital_knowledge import HospitalKnowledge
from agent.medical_intent import valid_reply


class MedicalRoutingTests(unittest.TestCase):
    def setUp(self):
        self.kb = HospitalKnowledge()
        self.context = {}

    def say(self, text):
        return self.kb.respond(text, self.context)

    def test_ordered_symptoms_and_topic_changes(self):
        for message, intent in (
            ('3 kun oldin burnim qonadi', 'NOSEBLEED'),
            ('Kecha yana qonadi', 'NOSEBLEED'),
            ('Hozir ham qon kelyapti', 'ACTIVE_NOSEBLEED'),
            ('Qo‘limni kuydirib oldim', 'BURN_INJURY'),
            ('Boshim qattiq og‘riyapti', 'HEADACHE'),
            ('Kecha isitmam chiqdi', 'FEVER'),
            ('Burnim bitib qolgan', 'NASAL_CONGESTION'),
            ('Burnimdan suv kelyapti', 'NASAL_DISCHARGE'),
            ('Yo‘talyapman', 'COUGH'),
            ('Nafasim qisilyapti', 'BREATHING_DIFFICULTY'),
            ('Ko‘nglim ayniyapti', 'NAUSEA'),
            ('Boshim aylandi', 'DIZZINESS'),
        ):
            with self.subTest(message=message):
                answer = self.say(message)
                self.assertEqual(answer['medical']['intent'], intent)
                self.assertEqual('kuyish' in answer['reply'].lower(), intent == 'BURN_INJURY')
                if intent == 'BREATHING_DIFFICULTY':
                    self.assertEqual(answer['intent'], 'emergency')

    def test_history_and_one_question_at_a_time(self):
        self.say('Boshim og‘riyapti')
        self.say('Kecha isitmam chiqdi')
        meta = self.say('3 kun oldin burnim qonagan edi')['medical']
        self.assertEqual(meta['context_symptoms'], ['headache', 'fever', 'nosebleed'])
        self.assertEqual(meta['symptom'], 'nose_bleeding')
        self.assertEqual(meta['onset'], '3_days_ago')
        self.assertEqual(meta['department'], 'ENT')
        self.assertEqual(meta['currently_active'], 'unknown')
        self.assertIn('bugun shifokorga', self.say('Kecha yana qonadi')['reply'])
        for text, stage in [('yo‘q', 'duration'), ('5 daqiqa', 'side'), ('ikkalasidan', 'headache'),
                            ('ha', 'fever'), ('yo‘q', 'weak')]:
            answer = self.say(text)
            self.assertEqual(self.context['nose_question'], stage)
            self.assertEqual(answer['reply'].count('?'), 1)
            self.assertTrue(answer['reply'].endswith(answer['medical']['next_question']))
        self.assertEqual(self.say('ha')['intent'], 'emergency')
        fresh = self.kb.respond('Burnim qonadi', {})
        self.assertEqual(fresh['medical']['context_symptoms'], ['nosebleed'])
        self.assertNotIn('Avval', fresh['reply'])

    def test_active_and_red_flags(self):
        for flag in ['20 daqiqadan beri', '15 minut', 'boshim aylanayapti', 'qon juda ko‘p kelyapti',
                     'nafasim qisilyapti', 'to‘xtamayapti', 'to‘xtamadi', 'boshimni urib oldim']:
            with self.subTest(flag=flag):
                self.context.clear()
                self.say('Burun qonashi')
                active = self.say('Ha, hozir ham')
                self.assertEqual(active['first_aid']['id'], 'nosebleed')
                self.assertIn('oldinga engashing', active['reply'])
                answer = self.say(flag)
                self.assertEqual(answer['medical']['next_action'], 'EMERGENCY')
                self.assertIn('103', answer['reply'])
                self.assertNotIn('?', answer['reply'])

    def test_no_stale_burn_or_medicine_reference(self):
        self.say('I burned my hand')
        self.context['rag_last_ids'] = ['aid:burns']
        rag = ContextualRag(self.kb)
        hits = rag.retrieve('Burnim qonayapti', self.context)['hits']
        self.assertEqual([hit['id'] for hit in hits], ['aid:nosebleed'])
        self.assertEqual([hits[0][key] for key in ('condition', 'language', 'document_type', 'source', 'verified')],
                         ['nosebleed', 'uz', 'first_aid', 'NHS', True])
        self.assertFalse(rag.retrieve('Burnimdan suv kelyapti', self.context)['hits'])
        answer = self.say('burnim qonayapti')
        self.assertEqual(self.context['last_reference'], 'aid:nosebleed')
        self.assertNotIn('rag_last_ids', self.context)
        self.assertFalse(valid_reply(answer['medical'], dict(answer, reply='Termik kuyish')))
        self.assertFalse(valid_reply(answer['medical'], dict(answer, sources=[{'id': 'burns'}])))
        self.assertFalse(valid_reply(answer['medical'], dict(answer, reply='Bosh og‘rig‘i')))
        self.assertFalse(valid_reply({'intent': 'BURN_INJURY'}, answer))
        self.assertFalse(valid_reply({'intent': 'HEADACHE'}, answer))

    def test_durations_do_not_reactivate_previous_headache(self):
        self.say('Boshim og‘riyapti')
        self.say('Burnimdan suv kelyapti')
        answer = self.say('ikki kundan beri')
        self.assertEqual(answer['medical']['duration'], {'count': 2, 'unit': 'day'})
        self.assertIn('LOR', answer['reply'])
        self.say('Isitmam chiqdi')
        self.assertEqual(self.say('38,5 daraja')['medical']['temperature_report'], '38,5 daraja')

    def test_spoken_correction_and_yes_are_not_queue_consent(self):
        for line in ('ancha yaxshiman lekin 2 kun oldin burnim qonadi',
                     'toʻxta burundan qo noqdi yʻni qonab ketdi termik uyga emas'):
            self.assertEqual(self.say(line)['medical']['intent'], 'NOSEBLEED')
        answer = self.say('aha albatta')
        self.assertEqual(answer['medical']['intent'], 'ACTIVE_NOSEBLEED')
        self.assertNotIn('action', answer)

    def test_spoken_correction_is_bound_to_the_question(self):
        for reply, expected in [('qonayapti', 'ACTIVE_NOSEBLEED'), ('qon kelyapti', 'ACTIVE_NOSEBLEED'),
                                ('bitgan', 'NASAL_CONGESTION'), ('suyuqlik kelyapti', 'NASAL_DISCHARGE')]:
            self.context.clear()
            self.assertEqual(self.say('aha kecha burnim qoraygan edi sababini topib ber')['medical']['intent'],
                             'NASAL_UNCLEAR')
            answer = self.say(reply)
            self.assertEqual(answer['medical']['intent'], expected)
            self.assertNotIn('jarohatga', answer['reply'])
        self.say('burnim qoraygan')
        self.assertNotIn('medical', self.say('barmog‘im qonayapti'))
        self.say('burnim qoraygan')
        self.say('LOR qaysi xonada?')
        self.assertIn('Qayerdan', self.say('qonayapti')['reply'])
        self.say('burnim qoraygan')
        self.assertEqual(self.say('rangi o‘zgardi')['medical']['intent'], 'NASAL_COLOR_CHANGE')

    def test_other_bleeding_does_not_inherit_nose(self):
        self.say('Burnim qonagan edi')
        self.assertNotIn('medical', self.say('Qo‘limdan qon ketmoqda'))
        self.assertNotIn('nose_question', self.context)
