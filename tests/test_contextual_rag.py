"""Conditional local retrieval stays small, current and separate from queue writes."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uzmax_server'))
from agent.hospital_knowledge import HospitalKnowledge


class ContextualRagTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('agent.contextual_rag'),
                             'Conditional RAG is missing')
        from agent.contextual_rag import ContextualRag
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        path=Path(self.temp.name)/'hospital.json'
        path.write_bytes((ROOT/'uzmax_server/config/hospital.json').read_bytes())
        self.kb=HospitalKnowledge(path)
        self.rag=ContextualRag(self.kb)

    def test_photo_consent_question_retrieves_relevant_rule_without_all_doctors(self):
        result=self.rag.retrieve('Suratimni saqlatishni xohlamasam nima bo‘ladi?',{})
        self.assertTrue(result['used'])
        self.assertIn('rule:consent',[hit['id'] for hit in result['hits']])
        self.assertLessEqual(len(result['hits']),4)
        self.assertNotIn('doctor:14',[hit['id'] for hit in result['hits']])
        self.assertIn('ixtiyoriy',result['prompt'])
        self.assertLessEqual(len(result['prompt']),6500)
        self.assertTrue(result['sources'])

    def test_greetings_and_unrelated_questions_do_not_retrieve(self):
        for query in ('salom','rahmat','2+2 nechchi','Menga Python siklini tushuntir'):
            with self.subTest(query=query):
                result=self.rag.retrieve(query,{'doctor_id':7,'headache':{'duration':{'count':14,'unit':'day'}}})
                self.assertFalse(result['used'])
                self.assertEqual(result['prompt'],'')

    def test_contextual_phone_question_selects_previous_doctor_and_preserves_missing_value(self):
        result=self.rag.retrieve('Uning raqami bormi?',{'doctor_id':7})
        self.assertTrue(result['used'])
        self.assertEqual(result['hits'][0]['id'],'doctor:7')
        self.assertIn('"phone": null',result['hits'][0]['text'])
        self.assertNotIn('+998',result['prompt'])

    def test_live_doctor_edit_is_used_and_a_route_is_grounded_in_map(self):
        doctor=next(d for d in self.kb.config['doctors'] if d['id']==7)
        doctor['phone']='+998 94 866 70 00'
        result=self.rag.retrieve('Nevrologga qanday yetib boraman?',{})
        hit=next(hit for hit in result['hits'] if hit['id']=='doctor:7')
        self.assertIn('+998 94 866 70 00',hit['text'])
        self.assertIn('305-xona',hit['text'])
        self.assertIn('Lift',hit['text'])

    def test_medical_references_have_sources_and_are_not_called_clinician_reviewed(self):
        result=self.rag.retrieve('Ibuprofen haqida umumiy ma’lumot',{})
        self.assertTrue(result['used'])
        self.assertIn('medicine:ibuprofen',[hit['id'] for hit in result['hits']])
        self.assertTrue(any(source.get('url','').startswith('https://') for source in result['sources']))
        self.assertIn('"clinician_reviewed": false',result['prompt'])

    def test_current_queue_is_whitelisted_never_indexed_and_context_is_read_only(self):
        context={'doctor_id':7,'headache':{'duration':{'count':14,'unit':'day'}}}
        before=json.dumps(context,sort_keys=True)
        queue={'queue_number':3,'estimated_wait_minutes':12,'doctor_id':7,'room':'305-xona',
               'patient_name':'PRIVATE_NAME','person_id':'private-id','phone':'secret-phone',
               'other_patients':[{'name':'other-secret'}]}
        result=self.rag.retrieve('Navbatim haqida batafsil tushuntir',context,patient_queue=queue)
        self.assertIn('"queue_number": 3',result['prompt'])
        self.assertNotIn('PRIVATE_NAME',result['prompt'])
        self.assertNotIn('other-secret',result['prompt'])
        self.assertEqual(json.dumps(context,sort_keys=True),before)
        next_query=self.rag.retrieve('Navbatim haqida batafsil tushuntir',{})
        self.assertNotIn('"queue_number": 3',next_query['prompt'])

    def test_followup_uses_last_first_aid_reference_but_unrelated_question_does_not(self):
        context={'rag_last_ids':['rule:consent']}
        self.kb.respond('qaynoq suvda kuyib qoldim',context)
        result=self.rag.retrieve('Nega muz qo‘ymaslik kerak?',context)
        self.assertTrue(result['used'])
        self.assertEqual(result['hits'][0]['id'],'aid:burns')
        self.assertIn('Muz',result['prompt'])
        unrelated=self.rag.retrieve('Nega osmon ko‘k?',context)
        self.assertFalse(unrelated['used'])

    def test_context_budget_rejects_whole_oversized_chunk_without_cutting_safety_text(self):
        rule=next(rule for rule in self.kb.config['rules'] if rule['id']=='consent')
        rule['text']='uzun ma’lumot ' * 1000
        result=self.rag.retrieve('Suratimni saqlatishni xohlamasam nima bo‘ladi?',{})
        self.assertLessEqual(len(result['prompt']),6500)
        self.assertTrue(all(hit['id']!='rule:consent' for hit in result['hits']))
        self.assertTrue(all(source['id']!='rule:consent' for source in result['sources']))

    def test_headache_onset_is_included_as_reported_context_without_guessing_drug(self):
        result=self.rag.retrieve('Bosh og‘rig‘i haqida tushuntir',{'headache':{'onset':'morning'},'pending_medicine':'prostomol'})
        self.assertTrue(result['used'])
        self.assertIn('"reported_onset": "morning"',result['prompt'])
        self.assertIn('"unverified_medicine": "prostomol"',result['prompt'])
