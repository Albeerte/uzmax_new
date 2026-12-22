"""Hospital answers remain useful without an LLM and never invent medical facts."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uzmax_server'))
from agent.hospital_knowledge import HospitalKnowledge


class HospitalKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'hospital.json'
        self.path.write_bytes((ROOT/'uzmax_server/config/hospital.json').read_bytes())
        self.kb = HospitalKnowledge(self.path)
        self.context = {}

    def test_already_provided_details_lead_to_offer_without_repeating(self):
        for text in ('Ikki kundan beri yo‘talyapman','Haroratim 38,5 daraja',
                     'Kechadan beri boshim og‘riyapti, boshqa alomat yo‘q'):
            with self.subTest(text=text):
                context={}
                answer=self.kb.respond(text,context)
                self.assertIn('navbatga yozaymi',answer['reply'])
                self.assertNotIn('route',answer)
                self.assertNotIn('action',answer)
                self.assertEqual(self.kb.respond('ha',context)['action'],'book')

    def test_priority_after_offer(self):
        for text in ('Boshimni urib oldim', 'Ko‘rishim xiralashdi', 'Yuragim og‘riyapti',
                     'Qusdim', 'Nafasim qisilyapti'):
            with self.subTest(text=text):
                context={}
                self.kb.respond('Kechadan beri boshim og‘riyapti',context)
                self.kb.respond('yo‘q',context)
                self.assertTrue(context.get('offered_queue'))
                answer=self.kb.respond(text,context)
                self.assertIn(answer['intent'],('urgent','emergency'))
                self.assertFalse(context.get('offered_queue'))
                self.assertNotEqual((self.kb.respond('ha',context) or {}).get('action'),'book')

    def test_headache_phone_and_directions_are_distinct_and_keep_context(self):
        doctor = self.kb.respond("biroz boshim ogʻriyapti qaysi doktorga borishim kerak",self.context)
        self.assertEqual(doctor['intent'],'doctor')
        self.assertEqual(doctor['doctor']['id'],5)
        self.assertIn('Terapevt',doctor['reply'])
        contact = self.kb.respond("telefon nomerini bersang",self.context)
        self.assertEqual(contact['intent'],'contact')
        self.assertEqual(contact['doctor']['id'],5)
        self.assertIn('kiritilmagan',contact['reply'])
        self.assertNotEqual(doctor['reply'],contact['reply'])
        route = self.kb.respond("u xonaga qanday boraman",self.context)
        self.assertEqual(route['intent'],'route')
        self.assertEqual(route['route']['origin']['id'],'entrance')
        self.assertEqual(route['route']['target']['room'],'101')
        self.assertTrue(route['route']['instructions'])

    def test_explicit_reception_contact_overrides_previous_doctor_without_booking(self):
        self.context['doctor_id'] = 5
        result = self.kb.respond("qabul shifokorini telefon nomerini bersang",self.context)
        self.assertEqual(result['intent'],'contact')
        self.assertEqual(result['doctor']['id'],1)
        self.assertNotEqual(result.get('action'),'book')
        self.assertNotRegex(result['reply'],r'\+998\s*\d')

    def test_queue_offer_accepts_only_the_next_answer_and_respects_refusal(self):
        for refusal in ("yo'q", "yoq navbatga yozmang", "navbatga yozilishni xohlamayman",
                        "navbatga qo'shmang", "navbatga olmang", "I don't want to join queue",
                        "do not book me", "не записывайте меня"):
            with self.subTest(refusal=refusal):
                context={}
                self.kb.respond('terapevtga bormoqchiman',context)
                answer=self.kb.respond(refusal,context)
                self.assertIsNotNone(answer)
                self.assertEqual(answer['intent'],'booking_declined')
                self.assertNotEqual(answer.get('action'),'book')
                self.assertFalse(context.get('offered_queue'))
                later=self.kb.respond('ha',context)
                self.assertNotEqual((later or {}).get('action'),'book')
        context={}
        self.kb.respond('terapevtga bormoqchiman',context)
        self.kb.respond('dori haqida savolim bor',context)
        answer=self.kb.respond('ha',context)
        self.assertNotEqual((answer or {}).get('action'),'book')
        self.kb.respond('terapevtga bormoqchiman',context)
        answer=self.kb.respond('Ha, albatta!',context)
        self.assertEqual(answer.get('action'),'book')
        self.assertEqual(answer['doctor']['id'],5)

    def test_how_to_join_queue_is_information_not_booking_consent(self):
        for text in ('terapevtga navbatga qanday yozilaman?', 'How can I join queue?',
                     'Как записаться к врачу?'):
            with self.subTest(text=text):
                context={}
                self.kb.respond('terapevtga bormoqchiman',context)
                answer=self.kb.respond(text,context)
                self.assertEqual(answer['intent'],'booking_info')
                self.assertNotEqual(answer.get('action'),'book')
                self.assertNotEqual((self.kb.respond('ha',context) or {}).get('action'),'book')

    def test_headache_duration_answer_advances_instead_of_repeating_onset_question(self):
        first=self.kb.respond("Salam, boshim og'riyapti, naqil-ey.",self.context)
        self.assertIn('qachondan',first['reply'].lower())
        second=self.kb.respond("14 kundan beri boshim og'riyapti. Sababini esa bilmayapman.",self.context)
        self.assertNotIn('qachondan',second['reply'].lower())
        self.assertIn('14 kun',second['reply'])
        self.assertIn('shifokor',second['reply'].lower())
        self.assertNotEqual(first['reply'],second['reply'])
        self.assertNotEqual(second.get('action'),'book')
        self.assertNotRegex(second['reply'],r'\d+\s*(mg|tabletka)')
        self.assertTrue(second['sources'])

    def test_headache_symptom_answer_moves_to_queue_offer_without_repeating_questions(self):
        self.kb.respond('boshim ogriyapti',self.context)
        self.kb.respond('ertalabdan',self.context)
        answer=self.kb.respond("yo'q, boshqa alomat yo'q",self.context)
        self.assertIsNotNone(answer)
        self.assertEqual(answer['intent'],'symptom_followup')
        self.assertNotIn('qachondan',answer['reply'].lower())
        self.assertNotIn('alomatlar ham bormi',answer['reply'].lower())
        self.assertIn('navbat',answer['reply'].lower())
        self.assertNotEqual(answer.get('action'),'book')
        self.assertTrue(answer['sources'])
        answer=self.kb.respond('ha',self.context)
        self.assertEqual(answer.get('action'),'book')
        self.assertEqual(answer['doctor']['id'],5)
        context={}
        self.kb.respond('boshim ogriyapti',context)
        self.kb.respond('ertalabdan',context)
        answer=self.kb.respond('ha',context)
        self.assertIn('Qanday',answer['reply'])
        self.assertNotEqual(answer.get('action'),'book')
        self.assertFalse(context.get('offered_queue'))

    def test_headache_medication_question_keeps_complaint_instead_of_generic_registry_reply(self):
        answer=self.kb.respond("Meni boshim og'riyapti, nima qilsam bo'ladi, qanday dori ichay.",self.context)
        self.assertIn('headache',self.context)
        self.assertNotIn('Dori nomini ayting',answer['reply'])
        self.assertNotIn('Hamma uchun mutlaqo',answer['reply'])
        self.assertIn('qachondan',answer['reply'].lower())
        self.assertNotRegex(answer['reply'],r'\d+\s*(mg|tabletka)')
        self.assertNotEqual(answer.get('action'),'book')

    def test_unknown_medicine_name_and_morning_onset_are_clarified_without_guessing(self):
        self.kb.respond("Meni boshim og'riyapti, nima qilsam bo'ladi, qanday dori ichay.",self.context)
        text="Prostomol ichmoqchiman, nima deb o'ylaysan? Yordam beradimi? Boshim og'rishiga. Ertalabdan boshlandi."
        answer=self.kb.respond(text,self.context)
        self.assertEqual(answer['intent'],'medicine_clarification')
        self.assertIn('ertalab',answer['reply'].lower())
        self.assertNotIn('qachondan',answer['reply'].lower())
        self.assertIn('faol modda',answer['reply'].lower())
        self.assertIn('prostomol',answer['reply'].lower())
        self.assertNotIn('paratsetamol',answer['reply'].lower())
        self.assertNotIn('prostata',answer['reply'].lower())
        self.assertIsNone(answer.get('medicine'))
        self.assertIn('onset',self.context['headache'])
        self.assertNotEqual(answer.get('action'),'book')

    def test_relative_onset_in_complaint_is_not_asked_again(self):
        for onset in ('ertalabdan','kechadan','kecha ertalabdan','bugun tushdan'):
            with self.subTest(onset=onset):
                context={}
                answer=self.kb.respond(f'Boshim {onset} beri ogriyapti',context)
                self.assertNotIn('qachondan',answer['reply'].lower())
                self.assertIn('onset',context['headache'])

    def test_medicine_clarification_preserves_onset_and_accepts_only_known_active_name(self):
        self.kb.respond('Boshim ogriyapti, qanday dori ichay?',self.context)
        self.kb.respond('Prostomol ichmoqchiman. Ertalabdan boshlandi.',self.context)
        answer=self.kb.respond('Paratsetamol ekan',self.context)
        self.assertEqual(answer['medicine']['id'],'paracetamol')
        self.assertNotIn('pending_medicine',self.context)
        self.assertEqual(self.context['headache']['onset'],'morning')
        self.assertNotIn('qachondan',answer['reply'].lower())
        self.assertNotRegex(answer['reply'],r'\d+\s*(mg|tabletka)')

    def test_short_morning_answer_has_no_new_duration_question(self):
        self.kb.respond('Boshim ogriyapti',self.context)
        answer=self.kb.respond('Ertalabdan boshlandi',self.context)
        self.assertIn('ertalab',answer['reply'].lower())
        self.assertNotIn('qachondan',answer['reply'].lower())

    def test_medicine_and_onset_do_not_override_emergency_signs(self):
        answer=self.kb.respond('Prostomol ichmoqchiman. Boshim ertalabdan ogriyapti, korishim yoqoldi',self.context)
        self.assertEqual(answer['intent'],'emergency')
        self.assertIn('103',answer['reply'])
        self.assertNotEqual(answer.get('action'),'book')

    def test_plain_drink_request_is_not_guessed_to_be_a_medicine(self):
        answer=self.kb.respond('Suv ichmoqchiman',{})
        self.assertIsNone(answer)

    def test_unidentified_drug_dose_question_stays_in_clarification(self):
        first=self.kb.respond('Prostomol ichmoqchiman. Ertalabdan boshim ogriyapti',self.context)
        answer=self.kb.respond('Dozasi qancha, necha mahal ichaman?',self.context)
        self.assertIsNotNone(answer)
        self.assertEqual(answer['intent'],'medicine_clarification')
        self.assertIn('faol modda',answer['reply'].lower())
        self.assertNotEqual(first['reply'],answer['reply'])
        self.assertNotRegex(answer['reply'],r'\d+\s*(mg|tabletka|mahal)')

    def test_short_or_spoken_duration_answers_keep_the_headache_context(self):
        for phrase in ('14 kundan beri',"o'n to'rt kundan beri",'ikki haftadan beri'):
            with self.subTest(phrase=phrase):
                context={}
                self.kb.respond('boshim ogriyapti',context)
                answer=self.kb.respond(phrase,context)
                self.assertIsNotNone(answer)
                self.assertEqual(answer['intent'],'symptom_followup')
                self.assertNotIn('qachondan',answer['reply'].lower())
                self.assertEqual(answer['doctor']['id'],5)
                self.assertNotEqual(answer.get('action'),'book')
                self.assertTrue(context['headache'].get('duration'))

    def test_duration_in_first_turn_is_not_asked_again_or_shared_between_patients(self):
        answer=self.kb.respond('14 kundan beri boshim ogriyapti',self.context)
        self.assertNotIn('qachondan',answer['reply'].lower())
        again=self.kb.respond('boshim hali ham ogriyapti',self.context)
        self.assertNotIn('qachondan',again['reply'].lower())
        other=self.kb.respond('boshim ogriyapti',{})
        self.assertIn('qachondan',other['reply'].lower())

    def test_headache_followup_red_flags_precede_duration_or_booking(self):
        self.kb.respond('14 kundan beri boshim ogriyapti',self.context)
        answer=self.kb.respond("Ko'rishim yo'qoldi",self.context)
        self.assertEqual(answer['intent'],'emergency')
        self.assertIn('103',answer['reply'])
        self.assertNotEqual(answer.get('action'),'book')

    def test_chat_direction_requests_include_spoken_steps_without_opening_map(self):
        phrases=('menga yo‘lni ayt','yo‘lni ber','nevrologga boradigan yo‘lni ayting',
                 'u yerga qanday borsam bo‘ladi','chapgami o‘ngami','meni u xonaga yo‘naltir',
                 'nevrologga yo‘l','qaysi tomonga boray')
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                answer=self.kb.respond(phrase,{'doctor_id':7})
                self.assertIsNotNone(answer)
                self.assertEqual(answer['intent'],'route')
                self.assertIn('305-xona',answer['reply'])
                self.assertIn('3-qavat',answer['reply'])
                self.assertIn('Lift',answer['reply'])
                self.assertIn('buril',answer['reply'])
                self.assertNotIn('Xaritada ajratilgan',answer['reply'])
                for step in answer['route']['instructions']:
                    self.assertIn(step,answer['reply'])
                self.assertNotEqual(answer.get('action'),'book')

    def test_unspecified_or_unknown_destination_asks_instead_of_inventing_route(self):
        context={}
        answer=self.kb.respond('menga yolni korsat',context)
        self.assertEqual(answer['intent'],'clarify')
        self.assertNotIn('route',answer)
        self.assertIn('Qaysi',answer['reply'])
        answer=self.kb.respond('nevrolog',context)
        self.assertEqual(answer['intent'],'route')
        self.assertIn('305-xona',answer['reply'])
        answer=self.kb.respond('999-xonaga yolni ayt',{'doctor_id':7})
        self.assertEqual(answer['intent'],'clarify')
        self.assertNotIn('route',answer)

    def test_turns_match_room_entrances_and_lift_goes_directly_to_target_floor(self):
        reception=self.kb.route(1)['instructions']
        therapist=self.kb.route(5)['instructions']
        self.assertTrue(reception[-1].startswith('O‘ngga burilib'))
        self.assertTrue(therapist[-1].startswith('Chapga burilib'))
        upper=self.kb.route(7)['instructions']
        lift_steps=[step for step in upper if step.startswith('Lift orqali')]
        self.assertEqual(len(lift_steps),1)
        self.assertIn('3-qavat',lift_steps[0])

    def test_all_doctors_have_accessible_demo_routes_from_floor_one_entrance(self):
        self.assertTrue(self.kb.config['is_demo'])
        self.assertEqual(self.kb.config['robot_location']['floor'],1)
        for doctor in self.kb.config['doctors']:
            route = self.kb.route(doctor['id'],accessible=True)
            self.assertEqual(route['path'][0]['id'],'entrance')
            self.assertEqual(route['path'][-1]['id'],'room-'+doctor['room'].split('-')[0])
            self.assertTrue(route['is_demo'])
            self.assertNotIn('stairs',[edge['kind'] for edge in route['edges']])
            if doctor['floor']>1:
                self.assertIn('lift',[edge['kind'] for edge in route['edges']])

    def test_booking_intent_is_separate_from_wait_time_and_room_questions(self):
        for text in ("navbatim nechanchi", "qabulga qancha kutaman", "qabul shifokori qaysi xonada"):
            result = self.kb.respond(text,self.context)
            self.assertNotEqual(result.get('action'),'book')
        self.kb.respond("terapevtga bormoqchiman",self.context)
        result = self.kb.respond("meni navbatga yozing",self.context)
        self.assertEqual(result.get('action'),'book')
        self.assertEqual(result['doctor']['id'],5)

    def test_emergency_comes_before_queue_or_medicine_and_never_gives_a_dose(self):
        result = self.kb.respond("boshim birdan juda qattiq ogʻridi, qoʻlim kuchsiz va nutqim buzildi",self.context)
        self.assertEqual(result['intent'],'emergency')
        self.assertIn('103',result['reply'])
        self.assertNotEqual(result.get('action'),'book')
        self.assertNotRegex(result['reply'],r'\d+\s*(?:mg|tabletka)')

    def test_medicines_are_references_not_a_harmless_list_or_prescriptions(self):
        result = self.kb.respond("insonlarga zarar qilmaydigan barcha dorilarni ayt",self.context)
        self.assertEqual(result['intent'],'medicine')
        self.assertIn('zararsiz',result['reply'].lower())
        self.assertTrue(result['sources'])
        result = self.kb.respond("paratsetamol haqida ayt",self.context)
        self.assertEqual(result['intent'],'medicine')
        self.assertTrue(result['medicine']['warnings'])
        self.assertNotRegex(result['reply'],r'\d+\s*(?:mg|tabletka)')

    def test_overdose_precedes_drug_reference_and_queue_number_is_not_a_phone(self):
        result=self.kb.respond('paratsetamolni juda kop ichdim',self.context)
        self.assertEqual(result['intent'],'emergency')
        self.assertIn('103',result['reply'])
        self.assertEqual(self.kb.respond('navbat nomerim qancha',self.context)['intent'],'queue_status')
        self.assertEqual(self.kb.respond('Karimova qaysi xonada',self.context)['doctor']['id'],6)

    def test_reception_with_name_offer_asks_who_the_visit_is_for(self):
        result = self.kb.respond("qabul qiling ism familiyasini beraman",self.context,person_name='Solijonov Abduholiq')
        self.assertEqual(result['intent'],'clarify')
        self.assertIn('Solijonov Abduholiq',result['reply'])
        self.assertNotEqual(result.get('action'),'book')

    def test_configuration_changes_are_validated_and_persisted(self):
        data = copy.deepcopy(self.kb.config)
        data['doctors'][0]['phone'] = '+998 94 866 70 00'
        self.kb.save(data)
        reloaded = HospitalKnowledge(self.path)
        self.assertEqual(reloaded.config['doctors'][0]['phone'],'+998 94 866 70 00')
        invalid = copy.deepcopy(data)
        invalid['robot_location']['node'] = 'missing-node'
        with self.assertRaises(ValueError):
            self.kb.save(invalid)
        self.assertEqual(json.loads(self.path.read_text(encoding='utf-8')),data)


if __name__=='__main__': unittest.main()
