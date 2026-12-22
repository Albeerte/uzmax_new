"""Local, source-backed hospital information; no LLM or queue side effects."""
from collections import deque
import json
from pathlib import Path
import re
from . import medical_intent as medical

CONFIG_DIR = Path(__file__).resolve().parents[1] / 'config'


def clean(text):
    text = str(text or '').lower()
    text = re.sub(r"['‘’ʻʼ`´]", '', text)
    return re.sub(r'\s+', ' ', text).strip()


def has(text, words):
    return any(clean(word) in text for word in words)


def matches_term(text, term):
    """Match a word/phrase with Uzbek endings, not an unrelated substring.

    In particular, 'bola' must not turn 'bo‘ladi' into a pediatric destination.
    """
    return bool(re.search(r'(?<!\w)'+re.escape(clean(term))+
                          r'(?:lar)?(?:im|ing|ingiz|i|m)?(?:ga|ni|ning|da|dan|mi)?(?!\w)', text))


def reported_duration(text, lang='uz-UZ'):
    ones={'bir':1,'ikki':2,'uch':3,'tort':4,'besh':5,'olti':6,'yetti':7,'sakkiz':8,'toqqiz':9}
    tens={'on':10,'yigirma':20,'ottiz':30,'qirq':40,'ellik':50,'oltmish':60,'yetmish':70,'sakson':80,'toqson':90}
    single='|'.join(ones)
    number=r'\d{1,4}|(?:'+'|'.join(tens)+r')(?:\s+(?:'+single+r'))?|'+single
    units={'kun':'day','hafta':'week','oy':'month','yil':'year','soat':'hour','daqiqa':'minute','minut':'minute',
           'days':'day','day':'day','weeks':'week','week':'week','months':'month','month':'month',
           'years':'year','year':'year','hours':'hour','hour':'hour',
           'дней':'day','дня':'day','день':'day','недели':'week','недель':'week','неделю':'week',
           'месяцев':'month','месяца':'month','месяц':'month','часов':'hour','часа':'hour','час':'hour'}
    match=re.search(r'(?<!\w)('+number+r')\s*('+'|'.join(units)+r')(?:дан|dan|dir|lar)?(?:\s*beri)?(?!\w)',clean(text))
    if not match:
        return None
    count=int(match[1]) if match[1].isdigit() else sum({**ones,**tens}[part] for part in match[1].split())
    return {'count':count,'unit':units[match[2]]} if count>0 else None


def duration_text(duration,lang):
    count=duration['count']; unit=duration['unit']
    if lang=='en-US':
        return f"for {count} {unit}{'s' if count!=1 else ''}"
    if lang=='ru-RU':
        return f"{count} "+{'day':'дн.','week':'нед.','month':'мес.','year':'лет','hour':'ч.','minute':'мин.'}[unit]
    return f"{count} "+{'day':'kundan beri','week':'haftadan beri','month':'oydan beri',
                       'year':'yildan beri','hour':'soatdan beri','minute':'daqiqadan beri'}[unit]


ONSET_LABELS={
    'yesterday_morning':('kecha ertalabdan','since yesterday morning','со вчерашнего утра'),
    'today_morning':('bugun ertalabdan','since this morning','с сегодняшнего утра'),
    'morning':('ertalabdan','since the morning','с утра'),
    'today':('bugundan','since today','сегодня'),
    'yesterday':('kechadan','since yesterday','со вчерашнего дня'),
    'afternoon':('tushdan','since the afternoon','с дневного времени'),
    'evening':('kechqurundan','since the evening','с вечера'),
}


def reported_onset(text):
    q=clean(text)
    patterns=[('yesterday_morning',r'\bkecha\s+ertalab(?:dan)?\b|since yesterday morning|со вчерашнего утра'),
              ('today_morning',r'\bbugun\s+ertalab(?:dan)?\b|since this morning|с сегодняшнего утра'),
              ('morning',r'\bertalabdan\b|since the morning|с утра'),
              ('today',r'\bbugun(?:dan)?\b'),
              ('yesterday',r'\bkecha(?:dan)?\b|since yesterday|со вчерашнего дня'),
              ('afternoon',r'\btushdan\b|since the afternoon'),
              ('evening',r'\bkechqurundan\b|since the evening|с вечера')]
    return next((key for key,pattern in patterns if re.search(pattern,q)),None)


def headache_timing(state,lang):
    if state.get('duration'):
        return duration_text(state['duration'],lang)
    labels=ONSET_LABELS.get(state.get('onset'))
    return labels[{'uz-UZ':0,'en-US':1,'ru-RU':2}.get(lang,0)] if labels else None


def remember_headache(text,context):
    state=context.setdefault('headache',{})
    duration=reported_duration(text)
    onset=reported_onset(text)
    if duration:
        state['duration']=duration
        state.pop('onset',None)
    elif onset:
        state['onset']=onset
        state.pop('duration',None)
    return state


def unverified_medicine_name(text):
    match=re.search(r'(?<!\w)([\w-]{3,40})\s+(?:ichmoqchi\w*|ichsam\b|ichay\b|qabul qilmoqchi\w*)',clean(text))
    ignored={'men','endi','bugun','ozim','uni','buni','shuni','qanday','dori','dorini','tabletka','tabletkani','suv','sut'}
    return match[1] if match and match[1] not in ignored else None


class HospitalKnowledge:
    def __init__(self, config_path=None):
        self.path = Path(config_path or CONFIG_DIR/'hospital.json')
        self.config = json.loads(self.path.read_text(encoding='utf-8-sig'))
        self.validate(self.config)
        self.medical = json.loads((CONFIG_DIR/'medical_reference.json').read_text(encoding='utf-8'))

    @staticmethod
    def validate(config):
        if not isinstance(config, dict) or not isinstance(config.get('is_demo'), bool):
            raise ValueError('Shifoxona konfiguratsiyasida is_demo belgisi kerak.')
        if not config.get('doctors') or not config.get('rooms') or not config.get('floors'):
            raise ValueError('Shifokor, xona va qavatlar ro‘yxati bo‘sh bo‘lmasin.')
        if not isinstance(config.get('name'),str) or not config['name'].strip():
            raise ValueError('Shifoxona nomini kiriting.')
        floors={floor['id'] for floor in config['floors']}
        if len(floors)!=len(config['floors']) or not all(isinstance(floor,int) and floor>0 for floor in floors):
            raise ValueError('Qavat IDlari yagona musbat butun son bo‘lsin.')
        if not all(isinstance(rule.get('title'),str) and isinstance(rule.get('text'),str) for rule in config.get('rules',[])):
            raise ValueError('Qoidalar sarlavha va matndan iborat bo‘lsin.')
        clinic_phone=str(config.get('phone') or '').strip()
        if clinic_phone and not re.fullmatch(r'\+?[0-9 ()-]{7,25}',clinic_phone):
            raise ValueError('Registratura telefoni noto‘g‘ri.')
        nodes = {item['id']: item for item in config.get('nodes', [])}
        if config.get('robot_location', {}).get('node') not in nodes:
            raise ValueError('Robot joylashuvi xaritadagi mavjud nuqta bo‘lishi kerak.')
        if len(nodes) != len(config.get('nodes', [])):
            raise ValueError('Xarita nuqta IDlari takrorlanmasin.')
        for node in nodes.values():
            if not all(isinstance(node.get(key), (int, float)) for key in ('x','y','floor')):
                raise ValueError('Xarita koordinatalari raqam bo‘lishi kerak.')
            if not (0 <= node['x'] <= 1000 and 0 <= node['y'] <= 560):
                raise ValueError('Xarita koordinatalari 1000×560 maydon ichida bo‘lsin.')
            if node['floor'] not in floors:
                raise ValueError('Xarita qavati mavjud bo‘lsin.')
        if config['robot_location'].get('floor') != nodes[config['robot_location']['node']]['floor']:
            raise ValueError('Robotning qavati xaritaga mos bo‘lsin.')
        rooms = {str(room['id']): room for room in config.get('rooms', [])}
        if len(rooms) != len(config.get('rooms', [])):
            raise ValueError('Xona raqamlari takrorlanmasin.')
        for room in rooms.values():
            if room.get('node') not in nodes:
                raise ValueError('Xona xaritada topilmadi.')
            if room.get('floor') != nodes[room['node']]['floor']:
                raise ValueError('Xona qavati xaritaga mos bo‘lsin.')
            if not all(isinstance(room.get(key),(int,float)) for key in ('x','y','width','height')):
                raise ValueError('Xona o‘lchamlari raqam bo‘lsin.')
            if not (0 <= room['x'] < 1000 and 0 <= room['y'] < 560 and
                    20 <= room['width'] <= 1000-room['x'] and 20 <= room['height'] <= 560-room['y']):
                raise ValueError('Xona xarita chegarasidan chiqmasin.')
        ids = set()
        for doctor in config.get('doctors', []):
            if not all(isinstance(doctor.get(key),str) and doctor[key].strip() for key in ('name','specialty')):
                raise ValueError('Shifokor ismi va mutaxassisligini kiriting.')
            if not isinstance(doctor.get('id'), int) or doctor['id'] in ids:
                raise ValueError('Shifokor IDlari yagona butun son bo‘lsin.')
            ids.add(doctor['id'])
            room = str(doctor.get('room','')).split('-')[0]
            if room not in rooms or doctor.get('floor') != rooms[room]['floor']:
                raise ValueError('Shifokor xona va qavati xaritaga mos bo‘lsin.')
            if rooms[room].get('doctor_id') != doctor['id']:
                raise ValueError('Xona shifokori IDsi mos bo‘lsin.')
            phone = str(doctor.get('phone') or '').strip()
            if phone and not re.fullmatch(r'\+?[0-9 ()-]{7,25}', phone):
                raise ValueError('Telefon faqat raqam, +, qavs va tirelardan iborat bo‘lsin.')
        adjacency = {key: [] for key in nodes}
        for edge in config.get('edges', []):
            if edge.get('a') not in nodes or edge.get('b') not in nodes:
                raise ValueError('Yo‘l mavjud nuqtalarni ulashi kerak.')
            if edge.get('kind') not in ('corridor','lift','stairs'):
                raise ValueError('Yo‘l turi corridor, lift yoki stairs bo‘lsin.')
            adjacency[edge['a']].append(edge['b'])
            adjacency[edge['b']].append(edge['a'])
        reached = {config['robot_location']['node']}
        pending = deque(reached)
        while pending:
            for next_node in adjacency[pending.popleft()]:
                if next_node not in reached:
                    reached.add(next_node)
                    pending.append(next_node)
        if any(room['node'] not in reached for room in rooms.values()):
            raise ValueError('Barcha xonalarga robot joyidan yo‘l bo‘lishi kerak.')
        if len(config.get('doctors', [])) > 100 or len(nodes)>1000:
            raise ValueError('Konfiguratsiya hajmi juda katta.')

    def save(self, data):
        self.validate(data)
        temporary = self.path.with_suffix('.json.partial')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        temporary.replace(self.path)
        self.config = data

    def sources(self, ids):
        return [source for source in self.medical['sources'] if source['id'] in ids]

    def doctor(self, doctor_id):
        return next((doctor for doctor in self.config['doctors'] if doctor['id']==doctor_id),self.config['doctors'][0])

    def choose_doctor(self, text, context, fallback=True):
        q = clean(text)
        for room in self.config['rooms']:
            if re.search(r'(?<!\d)'+re.escape(str(room['id']))+r'(?!\d)',q):
                return self.doctor(room['doctor_id'])
        if has(q,('qabul shifokor','reception doctor','врач первичного','registratura','shifoxona telefon','hospital phone')):
            return self.doctor(1)
        scored=[]
        for doctor in self.config['doctors']:
            score = 6 if matches_term(q,doctor['specialty']) else 0
            if clean(doctor['name']) in q:
                score += 8
            elif any(len(part)>4 and part not in {'qabul','shifokori','shifokor','doktor'}
                     and matches_term(q,part) for part in clean(doctor['name']).split()):
                score += 7
            for keyword in doctor.get('keywords',[]):
                word=clean(keyword)
                if word not in {'qabul','shifokor','doktor','vrach','navbat','test','qon'} and matches_term(q,word):
                    score += 1
            scored.append((score,doctor))
        score, doctor=max(scored,key=lambda item:item[0])
        return doctor if score else (self.doctor(context.get('doctor_id',1)) if fallback else None)

    def describe_route(self, path, edges, room, lang):
        """Turn-by-turn words from the same path that is drawn in the chat map."""
        sections=[]
        for start, end, edge in zip(path,path[1:],edges):
            if start['floor'] != end['floor']:
                kind=edge['kind']
                direction=None
            else:
                kind='walk'
                dx,dy=end['x']-start['x'],end['y']-start['y']
                if not dx and not dy:
                    continue
                direction=((dx>0)-(dx<0),(dy>0)-(dy<0))
            if sections and sections[-1][0]==kind and sections[-1][1]==direction:
                sections[-1]=(kind,direction,end)
            else:
                sections.append((kind,direction,end))
        label=self.config['robot_location']['label']
        steps=[{'uz-UZ':f'Boshlanish joyi: {label}.', 'en-US':f'Start at: {label}.',
                'ru-RU':f'Начало маршрута: {label}.'}[lang]]
        heading=None
        for kind,direction,end in sections:
            if kind!='walk':
                if lang=='uz-UZ':
                    steps.append(f'{"Lift orqali" if kind=="lift" else "Zina orqali"} {end["floor"]}-qavatga o‘ting.')
                elif lang=='en-US':
                    steps.append(f'Take the {"lift" if kind=="lift" else "stairs"} to floor {end["floor"]}.')
                else:
                    steps.append(f'Перейдите на {end["floor"]}-й этаж: {"на лифте" if kind=="lift" else "по лестнице"}.')
                heading=None
                continue
            turn='straight'
            if heading:
                cross=heading[0]*direction[1]-heading[1]*direction[0]
                dot=heading[0]*direction[0]+heading[1]*direction[1]
                turn='right' if cross>0 else 'left' if cross<0 else 'back' if dot<0 else 'straight'
            target=end.get('kind')
            if lang=='uz-UZ':
                movement={'straight':'Yo‘lak bo‘ylab to‘g‘ri','left':'Chapga burilib,','right':'O‘ngga burilib,','back':'Ortga burilib,'}[turn]
                goal=(f'{room["id"]}-xona eshigigacha' if end['id']==room['node'] else
                      'lift eshigigacha' if target=='lift' else 'zina oldigacha' if target=='stairs' else 'keyingi yo‘lak burilishigacha')
                steps.append(f'{movement} {goal} yuring.')
            elif lang=='en-US':
                movement={'straight':'Continue straight','left':'Turn left and continue','right':'Turn right and continue','back':'Turn around and continue'}[turn]
                goal=(f'the door of room {room["id"]}' if end['id']==room['node'] else
                      'the lift entrance' if target=='lift' else 'the stairs' if target=='stairs' else 'the next corridor turn')
                steps.append(f'{movement} to {goal}.')
            else:
                movement={'straight':'Идите прямо','left':'Поверните налево и идите','right':'Поверните направо и идите','back':'Развернитесь и идите'}[turn]
                goal=(f'двери кабинета {room["id"]}' if end['id']==room['node'] else
                      'входа в лифт' if target=='lift' else 'лестницы' if target=='stairs' else 'следующего поворота коридора')
                steps.append(f'{movement} до {goal}.')
            heading=direction
        return steps

    def route(self, doctor_id, accessible=True, lang='uz-UZ'):
        doctor=self.doctor(doctor_id)
        room=next(room for room in self.config['rooms'] if room['doctor_id']==doctor['id'])
        nodes={node['id']:node for node in self.config['nodes']}
        start=self.config['robot_location']['node']; target=room['node']
        adjacency={key:[] for key in nodes}
        for edge in self.config['edges']:
            if accessible and edge['kind']=='stairs':
                continue
            adjacency[edge['a']].append((edge['b'],edge))
            adjacency[edge['b']].append((edge['a'],edge))
        previous={start:None}; pending=deque([start])
        while pending and target not in previous:
            current=pending.popleft()
            for next_node, edge in adjacency[current]:
                if next_node not in previous:
                    previous[next_node]=(current,edge)
                    pending.append(next_node)
        if target not in previous:
            raise ValueError('Tanlangan xona uchun mos yo‘l topilmadi. Xodimdan yordam so‘rang.')
        path=[target]; edges=[]
        while previous[path[-1]] is not None:
            parent, edge=previous[path[-1]]
            path.append(parent); edges.append(edge)
        path.reverse(); edges.reverse()
        floor=room['floor']
        lang=lang if lang in ('uz-UZ','en-US','ru-RU') else 'uz-UZ'
        steps=self.describe_route([nodes[key] for key in path],edges,room,lang)
        return dict(is_demo=self.config['is_demo'],origin=nodes[start],target=dict(room=str(room['id']),floor=floor,doctor_id=doctor['id']),
                    path=[nodes[key] for key in path],edges=edges,floors=list(dict.fromkeys(nodes[key]['floor'] for key in path)),instructions=steps,accessible=accessible)

    def emergency(self, text):
        q=clean(text)
        danger=('nafas olmayap','nafas ololmay','hushsiz','hushdan ket','qattiq qon','qon ketmoqda','qon toxtamay',
                'nutqim buz','nutqi buz','qolim kuchsiz','yuzim qiyshay','kokragim juda','yurak xuruji','insult',
                'zahar ich','kimyoviy modda ich','not breathing','cannot breathe','unconscious','severe chest pain',
                'не дышит','без сознания','инсульт','сильная боль в груди',
                'zaharlanish','dori kop ich','dorini kop ich','overdose','отравлен','передозиров')
        sudden_headache=has(q,('boshim','bosh og','headache')) and has(q,('birdan','tosatdan','sudden')) and has(q,('juda qattiq','juda kuchli','extremely','worst'))
        medicine_overdose=has(q,('paratsetamol','paracetamol','ibuprofen','dori')) and has(q,('kop ichdim','kop ichib','ortiqcha ich','me yordan ortiq','too much'))
        headache_red_flag=has(q,('boshim','bosh og','headache')) and has(q,('boshimni urib','boshimga zarba','yuzim uvish','qolim uvish','tutqanoq tut',
            'gapirishim qiyin','yura olmay','hushimni yoqot','vision loss','seizure','boynim qot','korishim yoqoldi','gapira olmay','falaj','stiff neck','lost vision'))
        return has(q,danger) or sudden_headache or medicine_overdose or headache_red_flag

    def offer(self, context, doctor, lang, lead='', intent='symptom_followup'):
        context.pop('awaiting_doctor',None)
        context.update(doctor_id=doctor['id'], offered_queue=True)
        label = doctor['specialty'] if doctor['id'] != 1 else doctor['name']
        spoken = label if label.isupper() else label.lower()
        question = {
            'uz-UZ': f'Sizni {spoken} qabuliga navbatga yozaymi?',
            'en-US': f'Would you like to join the queue for {label}?',
            'ru-RU': f'Записать вас в очередь на приём ({label})?',
        }[lang]
        return dict(intent=intent, reply=(lead+' '+question).strip(), doctor=doctor,
                    sources=[], is_demo=self.config['is_demo'])

    def headache_response(self, text, context, doctor, lang):
        context.pop('rag_last_ids',None)
        context['last_reference']='aid:headache'
        state=remember_headache(text,context)
        known=headache_timing(state,lang)
        context.update(doctor_id=doctor['id'], offered_queue=False)
        if lang=='uz-UZ' and re.search(r'\b(?:boshqa (?:alomat|belgi)\w* yoq|boshqa joyim ogrimay)',text):
            return self.offer(context,doctor,lang,'Bosh og‘rig‘i sababini shifokor tekshirishi mumkin.')
        if has(text, ('doktor','shifokor','terapevt','which doctor','какому врачу')):
            return self.offer(context, doctor, lang, 'Terapevt ko‘rigidan boshlashingiz mumkin.' if lang=='uz-UZ' and doctor['specialty']=='Terapevt' else '', intent='doctor')
        if not known and not state.get('onset_asked'):
            state['onset_asked']=True
            reply={
                'uz-UZ':'Boshingiz og‘riyotgan ekan. Og‘riq qachondan beri bor?',
                'en-US':'I’m sorry your head hurts. When did the pain start?',
                'ru-RU':'Понимаю, у вас болит голова. Когда началась боль?',
            }[lang]
            context['awaiting_onset']=True
        else:
            state['onset_asked']=True
            context['awaiting_headache_symptoms']=True
            reply={
                'uz-UZ':(f'Boshingiz {known} og‘riyapti. ' if known else 'Tushundim. ')+
                    'Sababini aniqlash uchun shifokor ko‘rigi kerak. Boshqa alomatlar ham bormi?',
                'en-US':(f'Your headache has lasted {known}. ' if known else '')+
                    'A clinician can check the cause. Do you have other symptoms?',
                'ru-RU':(f'Голова болит {known}. ' if known else '')+
                    'Причину поможет выяснить врач. Есть ли другие симптомы?',
            }[lang]
        return dict(intent='symptom_followup', reply=reply, is_demo=self.config['is_demo'],
                    doctor=doctor, sources=self.sources(['headache']))

    def respond(self, text, context, lang='uz-UZ', person_name=''):
        q = clean(text)
        if lang == 'uz-UZ' and q.strip(' .!?') in ('rahmat', 'katta rahmat', 'raxmat', 'rahmat sizga'):
            context.pop('offered_queue', None)
            context.pop('nose_question', None)
            context.pop('awaiting_headache_symptoms', None)
            context.pop('awaiting_onset',None)
            if context.get('medical'):
                context['medical'] = {'context_symptoms': context['medical'].get('context_symptoms', [])}
            return dict(intent='thanks', reply='Arzimaydi. Salomat bo‘ling!', sources=[], is_demo=self.config['is_demo'])
        if lang=='uz-UZ' and re.search(r'\b(?:kokra[gk]|yura[gk])(?:im|da|imda)? (?:\w+ ){0,3}(?:ogri|sanch|siq|bosim)',q):
            context.clear()
            return dict(intent='emergency', is_demo=self.config['is_demo'], sources=self.sources(['chest','uz_103']),
                        reply='Ko‘krak og‘rig‘ini darhol navbatchi xodimga ayting. Og‘riq to‘satdan boshlanib o‘tmasa, tarqalsa yoki nafas qisishi bilan kechsa, 103 ga qo‘ng‘iroq qiling.')
        if context.get('headache') or re.search(medical.HEAD,q):
            if self.emergency('boshim ogriyapti '+q) and not (context.get('nose_question') or re.search(medical.NOSE,q)):
                return self._respond(text,context,lang,person_name)
            if lang=='uz-UZ' and has(q, ('qusib','qusya','qusdi','qayt qildim','korishim xira','kozim xira')) and not self.emergency(q) and not re.search(medical.PATTERNS['BREATHING_DIFFICULTY'],q):
                for field in ('offered_queue','awaiting_onset','awaiting_headache_symptoms'):
                    context.pop(field,None)
                return dict(intent='urgent', is_demo=self.config['is_demo'], sources=self.sources(['headache']),
                            reply='Bosh og‘rig‘i bilan bu alomatni kechiktirmay tekshirtiring. Navbat kutmay, hozir navbatchi tibbiyot xodimiga murojaat qiling.')
        intent = medical.classify(q, context)
        if intent == 'HEADACHE' and context.get('awaiting_headache_symptoms') and q.strip(' .,!') in (
                'faqat boshim ogriyapti','yoq faqat boshim ogriyapti','yoq, faqat boshim ogriyapti'):
            return self._respond(text,context,lang,person_name)
        duration = reported_duration(q)
        prior = context.get('medical', {})
        if not intent and lang == 'uz-UZ' and prior.get('next_question') and not context.get('offered_queue') and not self.emergency(q):
            followup = medical.short_followup(q, prior, duration)
            if followup:
                meta, reply = followup
                context['medical'] = meta
                answer = self.offer(context, self.doctor(context['doctor_id']), lang, reply)
                answer['medical'] = meta
                return answer
        if not intent:
            context.pop('nose_question', None)
            if prior:
                context['medical'] = {'context_symptoms': prior['context_symptoms']}
            if lang == 'uz-UZ' and re.fullmatch(r'(?:(?:ha|hozir|ham|yana) )*(?:qonaya[pb](?:ti|di)|qon kelyapti)[.!?]*', q):
                context.pop('offered_queue', None)
                return dict(intent='clarify', reply='Qon ko‘p ketayotgan bo‘lsa, darhol xodimni chaqiring yoki 103 ga qo‘ng‘iroq qiling. Qayerdan qon kelyapti?',
                            sources=self.sources(['uz_103']), is_demo=self.config['is_demo'])
            if (lang == 'uz-UZ' and not self.emergency(q) and
                    re.search(r'\b(?:sababini|sababi nima|nimadan boldi)\b', q) and
                    not re.search(r'\b(?:ogri|qon|dori|isitma|harorat|navbat|doktor|shifokor|xona raqam)', q)):
                context.pop('offered_queue', None)
                if context.get('headache'):
                    return self.offer(context,self.doctor(context['doctor_id']),lang,
                                      'Bosh og‘rig‘ining aniq sababini chat orqali bilib bo‘lmaydi. Buni shifokor tekshirishi kerak.')
                return dict(intent='clarify', reply='Nima bo‘lganini aniq tushunmadim. Qaysi alomatni sezgandingiz?',
                            sources=[], is_demo=self.config['is_demo'])
            return self._respond(text, context, lang, person_name)
        meta = medical.describe(q, context, intent, duration)
        context.pop('rag_last_ids', None)
        context.pop('last_reference', None)
        if medical.condition(intent) != 'nosebleed':
            context.pop('nose_question', None)
            context.pop('nose_details', None)
        if intent != 'HEADACHE':
            context.pop('awaiting_headache_symptoms', None)
            context.pop('awaiting_onset', None)
        context.pop('offered_queue', None)
        topic = medical.condition(intent)
        emergency = self.emergency(q) or (context.get('headache') and self.emergency('boshim ogriyapti '+q))
        if emergency and (topic != 'nosebleed' or has(q, ('hushsiz','nafas olmayap','insult','zahar','yurak xuruji'))
                          or self.emergency(re.sub(r'qon ketmoqda|qon toxtamay|qattiq qon', '', q))):
            answer = self._respond(text, context, lang, person_name)
        elif intent == 'NASAL_COLOR_CHANGE' and lang == 'uz-UZ':
            answer = dict(intent='symptom_followup', sources=[], is_demo=self.config['is_demo'],
                          reply='Burun rangining o‘zgarishi sababini chat orqali aniqlab bo‘lmaydi. Iltimos, navbatchi shifokorga ko‘rsating.')
            meta.update(next_action='CLINICAL_REVIEW')
        elif intent in medical.NASAL and lang == 'uz-UZ':
            doctor = self.choose_doctor('lor', {}, fallback=False) or self.doctor(1)
            context['doctor_id'] = doctor['id']
            answer = dict(intent='clarify', sources=[], is_demo=self.config['is_demo'])
            if topic == 'nosebleed':
                card = next(c for c in self.medical['first_aid'] if c['id']=='nosebleed')
                context['last_reference'] = 'aid:nosebleed'
                answer['reply'] = medical.nose_reply(q, context, meta, duration, card)
                answer['sources'] = self.sources(card['source_ids'])
                if meta['next_action'] == 'EMERGENCY':
                    answer['intent'] = 'emergency'
                elif intent == 'ACTIVE_NOSEBLEED':
                    answer.update(intent='first_aid', first_aid=card)
                else:
                    answer['intent'] = 'symptom_followup'
            else:
                context.pop('nose_question', None)
                answer['reply'] = {
                    'NASAL_CONGESTION':'Burun bitishi qachondan beri davom etyapti?',
                    'NASAL_DISCHARGE':'Burningizdan suyuqlik qachondan beri kelyapti?',
                    'NASAL_UNCLEAR':'Burningiz bitganmi, suyuqlik kelyaptimi yoki qonayaptimi?',
                }[intent]
                if intent == 'NASAL_UNCLEAR' and 'qoray' in q:
                    answer['reply'] = 'Burningiz rangi o‘zgardimi yoki burningiz qonadimi?'
        elif intent == 'BREATHING_DIFFICULTY' and lang == 'uz-UZ':
            answer = dict(intent='emergency', is_demo=self.config['is_demo'],
                          reply='Nafasingiz qisilyapti. Darhol navbatchi xodimni chaqiring. Nafas olish juda qiyin bo‘lsa yoki gapira olmasangiz, 103 ga qo‘ng‘iroq qiling.',
                          sources=self.sources(['breathing','uz_103']))
        elif intent in {'FEVER','COUGH','NAUSEA','DIZZINESS'} and lang == 'uz-UZ' and not has(q,(
                'doktor','shifokor','navbat','xona','dori','telefon','yozing','qabul','ichsam','paratsetamol','ibuprofen')):
            context['doctor_id'] = (self.choose_doctor('terapevt', {}, fallback=False) or self.doctor(1))['id']
            answer = dict(intent='symptom_followup', is_demo=self.config['is_demo'], sources=[], reply={
                'FEVER':'Haroratingiz hozir necha daraja?',
                'COUGH':'Yo‘tal qachondan beri davom etyapti?',
                'NAUSEA':'Ko‘nglingiz qachondan beri ayniyapti?',
                'DIZZINESS':'Hozir ham boshingiz aylanyaptimi?',
            }[intent])
        else:
            if intent == 'HEADACHE' and not self.choose_doctor(q, {}, fallback=False):
                context['doctor_id'] = (self.choose_doctor('terapevt', {}, fallback=False) or self.doctor(1))['id']
            answer = self._respond(text, context, lang, person_name)
        if not answer:
            return None
        if (lang=='uz-UZ' and answer['intent'] in ('symptom_followup','clarify')
                and intent in ('COUGH','NAUSEA','NASAL_CONGESTION','NASAL_DISCHARGE','FEVER')):
            temperature = re.search(r'\b(?:haroratim|isitmam|temperaturam)\s*(\d{2}(?:[,.]\d+)?)\b',q)
            if intent=='FEVER' and temperature:
                meta['temperature_report']=temperature[1]
                answer=self.offer(context,self.doctor(context['doctor_id']),lang,'Haroratingizni qayd etdim.')
            elif intent!='FEVER' and (duration or reported_onset(q)):
                meta['duration']=duration or reported_onset(q)
                lead='Burun bilan bog‘liq shikoyatingizni tushundim.' if intent in medical.NASAL else 'Tushundim.'
                answer=self.offer(context,self.doctor(context['doctor_id']),lang,lead)
            if context.get('offered_queue'):
                meta.update(next_action='CLINICAL_REVIEW')
        if answer['intent'] == 'emergency':
            meta.update(next_action='EMERGENCY', department='emergency')
        elif answer['intent'] == 'first_aid':
            meta['next_action'] = 'FIRST_AID'
        if not medical.valid_reply(meta, answer):
            clarification = ('Burun bilan bog‘liq shikoyatingizni aniqlashtira olasizmi?' if intent in medical.NASAL
                             else 'Qaysi shikoyat sizni bezovta qilyapti?')
            answer = dict(intent='clarify', reply=clarification,
                          sources=[], is_demo=self.config['is_demo'])
            context.pop('nose_question', None)
            context.pop('last_reference', None)
            meta.update(next_action='ASK_CLARIFYING_QUESTION', next_question=None)
            if emergency or meta['department'] == 'emergency':
                answer.update(intent='emergency', reply='Darhol xodimni chaqiring yoki 103 ga qo‘ng‘iroq qiling.')
                meta.update(next_action='EMERGENCY', department='emergency')
        if meta['next_action']=='CLINICAL_REVIEW' and topic=='nosebleed' and not meta.get('next_question') and not meta.get('currently_active'):
            answer.update(self.offer(context,doctor,lang,answer['reply']))
        if answer['reply'].endswith('?'):
            meta['next_question'] = re.split(r'(?<=[.!?])\s+', answer['reply'])[-1]
        context['medical'] = meta
        answer['medical'] = meta
        return answer

    def _respond(self, text, context, lang='uz-UZ', person_name=''):
        q=clean(text)
        if not q: return None
        lang=lang if lang in ('uz-UZ','ru-RU','en-US') else 'uz-UZ'
        doctor=self.choose_doctor(q,context)
        if re.search(medical.HEAD,q) and doctor['id']==1 and 'qabul shifokor' not in q:
            doctor=self.choose_doctor('terapevt', {}, fallback=False) or doctor
        prefix={'uz-UZ':'Namunaviy shifoxonada: ','en-US':'In the demo hospital: ','ru-RU':'В демонстрационной больнице: '}[lang] if self.config['is_demo'] else ''
        def result(intent,reply,**extra):
            return dict(intent=intent,reply=reply,is_demo=self.config['is_demo'],sources=[],**extra)
        # A short yes/no answers the immediately preceding queue offer only.
        # Consume it even when this turn asks about an unrelated subject.
        queue_offered=bool(context.pop('offered_queue',False))
        symptom_question=bool(context.pop('awaiting_headache_symptoms',False))
        onset_question=bool(context.pop('awaiting_onset',False))
        short_answer=re.sub(r'[^\w\s]',' ',q)
        short_answer=re.sub(r'\s+',' ',short_answer).strip()
        if self.emergency(q) or (context.get('headache') and self.emergency('boshim ogriyapti '+q)):
            card=next((card for card in self.medical['first_aid'] if card['emergency'] and has(q,card['keywords'])),None)
            reply={'uz-UZ':'Navbat kutmang. Darhol yoningizdagi xodimni chaqiring yoki 103 ga qo‘ng‘iroq qiling.',
                   'en-US':'Do not wait in the queue. Call nearby medical staff or dial 103 immediately.',
                   'ru-RU':'Не ждите очереди. Немедленно позовите медперсонал или звоните 103.'}[lang]
            if card and lang=='uz-UZ': reply+=' '+' '.join(card['steps']+card['avoid'])
            answer=result('emergency',reply,first_aid=card)
            answer['sources']=self.sources(card['source_ids'] if card else ['headache','uz_103'])
            return answer
        target = self.choose_doctor(q, {}, fallback=False)
        if queue_offered and target and target['id']!=context.get('doctor_id') and re.match(r'^(yoq|boshqa) ',short_answer) and not has(q,('yozma','kerak emas','xohlamay')):
            return self.offer(context,target,lang,intent='doctor')
        refused=(queue_offered and (has(q,('hali emas','hozir emas','keyinroq','hozircha yoq')) or short_answer in ('yoq','yoq rahmat','kerak emas','no','no thanks','нет','hozir emas','keyin','shart emas') or
                  re.match(r'^(?:yoq|kerak emas|hozir emas|shart emas)\b',short_answer))) or has(q,(
            'yozib qoymang','yozib qoyma','yozib bermang','yozilmayman','yozilmoqchi emas','yozishni istamay','yozilishni istamay','yozish kerak emas',
            'yozmang','yozma','yozilishni xohlamay','navbat kerak emas','navbatga qoshmang','navbatga olmang',
            'dont book','do not book','dont want to join','do not want to join',
            'do not put me in','не записывай','не хочу запис'))
        if refused:
            return result('booking_declined',{
                'uz-UZ':'Tushunarli, yangi navbatga yozmayman. Mavjud navbat o‘zgarmaydi. Yana qanday yordam beray?',
                'en-US':'Understood, I will not make a new booking. Any existing queue entry is unchanged. How else can I help?',
                'ru-RU':'Хорошо, новую запись не создаю. Существующая очередь не меняется. Чем ещё помочь?',
            }[lang])
        medicine=next((item for item in self.medical['medicines'] if any(
            re.search(r'(?<!\w)'+re.escape(clean(alias))+r'(?:ni|ning|ga|dan|lar)?(?!\w)',q) for alias in item['aliases'])),None)
        headache_query=has(q,('boshim og','bosh og','headache','головная боль')) or bool(
            re.search(r'(?<!\w)bosh(?:im|ingiz|i)?\s+(?:\w+\s+){0,4}ogri',q))
        unknown_name=None if medicine else unverified_medicine_name(q)
        dose_request=has(q,('doza','nechta tabletka','qancha ich','necha mahal','qanday ich','dosage','dose','доза'))
        pending_dose=not medicine and not unknown_name and context.get('pending_medicine') and dose_request
        if pending_dose:
            unknown_name=context['pending_medicine']
        if unknown_name:
            timing=None
            if headache_query or context.get('headache'):
                timing=headache_timing(remember_headache(q,context),lang)
                context['last_reference']='aid:headache'
                context.pop('rag_last_ids',None)
            context['pending_medicine']=unknown_name
            if lang=='en-US':
                reply=(f'I understand the headache has been present {timing}. ' if timing else '')+f'I could not reliably identify “{unknown_name}”. What is the exact name or active ingredient on its package?'
            elif lang=='ru-RU':
                reply=(f'Понимаю, головная боль началась {timing}. ' if timing else '')+f'Не удалось надёжно определить препарат «{unknown_name}». Какое точное название или действующее вещество указано на упаковке?'
            else:
                reply=(f'Bosh og‘rig‘i {timing} boshlanganini tushundim. ' if timing else '')+f'“{unknown_name.capitalize()}” nomidagi dorini ishonchli aniqlay olmadim; bosh og‘rig‘iga yordam berishini tasdiqlay olmayman. Qutisidagi aniq nomi yoki faol moddasini ayta olasizmi?'
            if pending_dose:
                reply={
                    'uz-UZ':'Dori hali aniqlanmagan, shuning uchun dozasini ayta olmayman. Qutidagi aniq nomi yoki faol moddasini ayting.',
                    'en-US':'The medicine is not identified, so I cannot give a dose. Please read the exact name or active ingredient from the package.',
                    'ru-RU':'Препарат ещё не определён, поэтому дозу назвать нельзя. Прочитайте точное название или действующее вещество с упаковки.',
                }[lang]
            answer=result('medicine_clarification',reply,medicine=None)
            answer['sources']=self.sources(['uz_registry','uz_rx'])
            return answer
        choosing_medicine=has(q,('qanday dori','qaysi dori','dori ich','nima ich','what medicine','какое лекарство'))
        if not medicine and choosing_medicine and (headache_query or context.get('headache')):
            answer=self.headache_response(q,context,doctor,lang)
            notice={
                'uz-UZ':'Bosh og‘rig‘ida dori tanlash uchun yosh, allergiya va boshqa dorilarni farmatsevt yoki shifokor bilan hisobga olish kerak. ',
                'en-US':'For headache medicines, a pharmacist or clinician needs to consider age, allergies and other medicines. ',
                'ru-RU':'При выборе лекарства от головной боли врач или фармацевт должен учитывать возраст, аллергию и другие препараты. ',
            }[lang]
            answer['reply']=notice+answer['reply']
            return answer
        if medicine or has(q,('dori','dorilar','zararsiz','medicine','medication','лекарств')):
            if medicine:
                if headache_query or context.get('headache'):
                    remember_headache(q,context)
                context.pop('pending_medicine',None)
                context.pop('rag_last_ids',None)
                context['last_reference']='medicine:'+medicine['id']
                reply=medicine['name']+': '+medicine['summary']+' '+medicine['warnings'][0]+' Yosh, allergiya va boshqa dorilarni hisobga olib, farmatsevt yoki shifokor bilan aniqlashtiring.'
            else:
                reply='Hamma uchun mutlaqo zararsiz dori yo‘q. Dori nomini ayting: qo‘llanilishi va muhim ehtiyot choralarini ko‘rsataman. O‘zbekistondagi ro‘yxatdan o‘tish va retsept holatini Dorilar bo‘limidagi rasmiy reyestrdan tekshirish mumkin.'
            if lang=='en-US': reply='No medicine is risk-free for everyone. Use the Medicines section to check the official Uzbekistan registry. A pharmacist or clinician must consider age, allergies, pregnancy and other medicines; I do not prescribe a personal dose.'
            if lang=='ru-RU': reply='Полностью безвредных для всех лекарств нет. В разделе «Dorilar» доступен официальный реестр Узбекистана. Учитывайте возраст, аллергию, беременность и другие препараты; индивидуальную дозу назначает специалист.'
            answer=result('medicine',reply,medicine=medicine)
            answer['sources']=self.sources(medicine['source_ids'] if medicine else ['uz_registry','uz_rx','uz_antibiotics'])
            return answer
        first_aid=next((card for card in self.medical['first_aid'] if (
            re.search(medical.BURN, q) if card['id']=='burns' else has(q,card['keywords']))),None)
        if not first_aid and re.search(r'(?<!\w)bosh(?:im|ingiz|i)?\s+(?:\w+\s+){0,4}ogri',q):
            first_aid=next(card for card in self.medical['first_aid'] if card['id']=='headache')
        if has(q,('birinchi yordam','first aid','первая помощь')) or (first_aid and first_aid['id']!='headache'):
            if not first_aid:
                return result('first_aid','Avval joy xavfsizligini tekshiring. Hayotga xavf bo‘lsa 103 va yoningizdagi xodimni chaqiring. Qanday holat yuz berdi?',first_aid=None)
            card=first_aid
            context.pop('rag_last_ids',None)
            context['last_reference']='aid:'+card['id']
            reply=card['title']+': '+' '.join(card['steps'])+' '+' '.join(card['avoid'])
            answer=result('first_aid',reply,first_aid=card)
            answer['sources']=self.sources(card['source_ids'])
            return answer
        if has(q,('qoida','qoidalar','ichki tartib','tashrif','rozilik','maxfiylik','hospital rules','правила','конфиденциаль')):
            return result('rules','Namunaviy tartib: qabul uchun ro‘yxatdan o‘ting, navbatga rioya qiling, xodimga allergiya va doimiy dorilar haqida ayting. Shoshilinch alomatlarda navbat kutmang. To‘liq ichki tartib Qoidalar bo‘limida.',rules=self.config['rules'])
        if person_name and has(q,('ism familiya','ism-familiya')) and has(q,('beraman','aytaman','qabul qiling')):
            return result('clarify',f'{person_name}, siz ro‘yxatdan o‘tgansiz. Qabul o‘zingiz uchunmi yoki boshqa bemorning ism-familiyasini bermoqchimisiz?')
        if has(q,('telefon','kontakt','phone','contact','телефон','номер телефон')) or (has(q,('nomer','raqamini')) and not has(q,('navbat','очеред','queue'))):
            context['doctor_id']=doctor['id']
            contact=doctor.get('phone') or (self.config.get('phone') if doctor['id']==1 else None)
            if lang=='en-US': reply=f'{doctor["name"]}: '+(f'phone {contact}.' if contact else 'No verified phone number has been entered. Please ask reception.')
            elif lang=='ru-RU': reply=f'{doctor["name"]}: '+(f'телефон {contact}.' if contact else 'Проверенный телефон не указан. Уточните в регистратуре.')
            else: reply=f'{doctor["name"]} uchun '+(f'telefon: {contact}.' if contact else 'telefon raqami kiritilmagan. Uni registratura xodimidan aniqlashtiring.')
            return result('contact',prefix+reply,doctor=doctor)
        route_requested=has(q,('xarita','qaysi xona','qaysi xonada','qayerda','qanday bor','qanday yet','qavat',
                  'yol korsat','yolni','yolini','yonaltir','qayerdan yur','qanday yur','chapgami','ongami',
                  'qanaqa bor','qaysi tomon','qaysi yonalish',
                  'map','directions','which room','how do i get','где кабинет','как пройти','карта')) or bool(
                      re.search(r'(?<!\w)yol(?:i|ga|ni|ini|im|imiz)?(?!\w)',q))
        if route_requested or (context.get('awaiting_route') and self.choose_doctor(q,{},fallback=False)):
            requested_room=re.search(r'(?<!\d)(\d{2,4})\s*[- ]?\s*xona',q)
            if requested_room and not any(str(room['id'])==requested_room[1] for room in self.config['rooms']):
                context['awaiting_route']=True
                return result('clarify',f"{requested_room[1]}-xona xarita bazasida topilmadi. Shifokor nomini yoki boshqa xona raqamini ayting.")
            if not context.get('doctor_id') and not self.choose_doctor(q,{},fallback=False):
                context['awaiting_route']=True
                return result('clarify',{'uz-UZ':'Qaysi shifokor yoki xonaga boradigan yo‘lni ko‘rsatay?',
                                        'en-US':'Which doctor or room would you like directions to?',
                                        'ru-RU':'К какому врачу или в какой кабинет показать маршрут?'}[lang])
            context['doctor_id']=doctor['id']
            context['awaiting_route']=False
            context['offered_queue']=False
            route=self.route(doctor['id'],lang=lang)
            instructions='\n'.join(f'{index}. {step}' for index,step in enumerate(route['instructions'],1))
            return result('route',prefix+doctor['name']+f' — {doctor["floor"]}-qavat, {doctor["room"]}.\n'+instructions,doctor=doctor,route=route)
        queue_question=has(q,('navbat','qabulga','queue','очеред')) and has(q,('qancha','nechanchi','kut','nomer','raqam','how long','position','сколько'))
        if (queue_offered or target) and has(q,('qancha kut','qancha vaqt','qancha odam','necha kishi','necha daqiqa','kutish vaqti','how long','сколько ждать')):
            return self.offer(context,doctor,lang,intent='wait_estimate')
        if queue_question:
            return result('queue_status','Faol navbatingiz va taxminiy kutish vaqtini tekshiraman.',doctor=doctor)
        booking_info=has(q,('qanday yozil','qayerda yozil','qayerdan yozil','qanday navbat ol',
                           'how can i join','how do i join','how to join','how do i book','how can i book','как записаться'))
        if booking_info:
            return result('booking_info',{
                'uz-UZ':'Navbat olish uchun avval ism-familiyangiz bilan ro‘yxatdan o‘ting. Keyin shifokorni aytib, “navbatga yozing” deb so‘rang. Bu savolning o‘zi navbatni o‘zgartirmaydi.',
                'en-US':'Register with your full name, then name the doctor and ask to join the queue. Asking how to book does not change your queue entry.',
                'ru-RU':'Сначала зарегистрируйтесь по имени и фамилии, затем назовите врача и попросите записать в очередь. Вопрос о порядке записи очередь не меняет.',
            }[lang],doctor=doctor)
        # Whole imperatives only. "Yozib bering" about a prescription is not a booking.
        consent = queue_offered and short_answer in (
            'ha','xa','aha','mayli','albatta','ha albatta','aha albatta','hop','xop','ha mayli',
            'roziman','ha roziman','ha iltimos','boladi','yes','yes please','да','да пожалуйста')
        request = bool(re.search(r'\b(?:yozing|yozgin|yoz|yozib (?:qoy|ber)(?:ing|gin)?|yozilmoqchiman|'
                                 r'navbatga (?:ol|qosh)(?:ing)?|royxatga ol(?:ing)?|qabul qiling|'
                                 r'book me|join (?:the )?queue|запишите|хочу записаться)\b', short_answer))
        scope = queue_offered or target or (context.get('doctor_id') and short_answer in (
            'yozing','yozib qoying','yozib bering','ha yozing','meni yozing')) or has(q,(
            'navbat','royxatga','qabul','korikka','doktor','shifokor','book me','queue','запиш'))
        booking = (consent or (request and scope)) and '?' not in q and not has(q,(
            'retsept','yozib bersangiz','xohlamay','kerakmas','lekin','ammo','mumkinmi','faqat malumot',
            'yoq','emas','keyin','kerakmi','olamanmi','boshqa bemor','shartmi','ismim','familiyam','manzil','malumot'))
        tentative=has(q,('yozilishni xohlayman','navbatga olish mumkinmi','navbat olmoqchi','navbatga turmoqchi'))
        if not booking and not queue_offered and ((request and scope) or tentative):
            if target or context.get('doctor_id'):
                return self.offer(context,doctor,lang,intent='doctor')
            context['awaiting_doctor']=True
            return result('clarify',{'uz-UZ':'Qaysi shifokor qabuliga yozilmoqchisiz?',
                'en-US':'Which doctor would you like to see?', 'ru-RU':'К какому врачу вас записать?'}[lang])
        if queue_offered and not booking and (request or tentative or short_answer.startswith(('ha ', 'mayli ', 'xa ')) or
                short_answer in ('ha','xa','mayli','nima','bilmadim','bilmayman','roziman')):
            return self.offer(context, doctor, lang, intent='clarify')
        if queue_offered and target and not booking and target['id']!=context.get('doctor_id') and not medical.classify(q,context):
            return self.offer(context,target,lang,intent='doctor')
        if booking and not target and re.search(r'\bkuch (?:shifokor|doktor)', q):
            eye = self.choose_doctor('oftalmolog', {}, fallback=False)
            if eye:
                context.update(doctor_id=eye['id'], offered_queue=True)
                return result('clarify', 'Ko‘z shifokori, ya’ni oftalmolog qabuliga yozilmoqchimisiz?')
        if booking and not target and re.search(r'\b(?!meni |shu |osha |bir |bu |iltimos |ha |qabul )\w+ (?:shifokori|doktori)', q):
            return result('clarify','Qaysi mutaxassisga yozilmoqchisiz?')
        if booking:
            if not target and not context.get('doctor_id') and not headache_query and not has(q,('qabul shifokor','registratura')):
                context['awaiting_doctor']=True
                return result('clarify',{'uz-UZ':'Qaysi shifokor qabuliga yozilmoqchisiz?',
                    'en-US':'Which doctor would you like to see?', 'ru-RU':'К какому врачу вас записать?'}[lang])
            context['doctor_id']=doctor['id']
            return result('booking_request','',doctor=doctor,route=self.route(doctor['id'],lang=lang),action='book')
        if onset_question and lang=='uz-UZ' and short_answer in ('ha','yoq','xa','aha','albatta'):
            context['awaiting_onset']=True
            return result('symptom_followup','Bosh og‘rig‘i qachon boshlanganini taxminan ayting. Masalan, bugun yoki kecha.')
        if onset_question and short_answer in ('avvalroq','oldinroq','eslolmayman','bilmayman','aniq bilmayman','esimda yoq','aniq emas','bilmadim','не знаю','not sure'):
            return self.headache_response(q,context,doctor,lang)
        negative_symptoms=short_answer in ('yoq','yoq boshqa alomat yoq','boshqa alomat yoq','boshqa yoq',
            'yoq faqat boshim ogriyapti','faqat boshim ogriyapti','yoq boshqa hech narsa','hech narsa','no','no other symptoms','нет','других симптомов нет')
        positive_symptoms=short_answer in ('ha','ha bor','yes','да','есть')
        if symptom_question and context.get('headache') and (negative_symptoms or positive_symptoms):
            context['headache']['other_symptoms_reported']=positive_symptoms
            if negative_symptoms:
                answer=self.offer(context,doctor,lang,{'uz-UZ':'Tushundim.', 'en-US':'Understood.', 'ru-RU':'Понятно.'}[lang])
                answer['sources']=self.sources(['headache'])
                return answer
            context['awaiting_headache_symptoms']=True
            return result('symptom_followup',{'uz-UZ':'Qanday qo‘shimcha alomatlar bor?',
                'en-US':'What other symptoms do you have?', 'ru-RU':'Какие ещё симптомы есть?'}[lang],doctor=doctor)
        doctor_question=has(q,('doktor','shifokor','terapevt','qabul','doctor','physician','врач'))
        duration_reply=(onset_question and context.get('headache') and not first_aid and
                        not has(q,('korin','qabul','navbat','yozil','doktor','shifokor')) and
                        (reported_duration(q,lang) or reported_onset(q)) and not self.choose_doctor(q,{},fallback=False))
        if (first_aid and first_aid['id']=='headache') or duration_reply:
            return self.headache_response(q,context,doctor,lang)
        known_symptom=first_aid is not None or any(matches_term(q,keyword) for doctor in self.config['doctors'] if doctor['id']!=1 for keyword in doctor.get('keywords',[]))
        if context.pop('awaiting_doctor',False) and target:
            return self.offer(context,doctor,lang,intent='doctor')
        if doctor_question or known_symptom:
            if lang=='uz-UZ' and not has(q,('qaysi','kim','qayer','qanaqa','bormi','xona','nomi')):
                return self.offer(context,doctor,lang,intent='doctor')
            context['doctor_id']=doctor['id']
            context['offered_queue']=True
            if lang=='en-US': reply=f'For an initial assessment, see {doctor["specialty"]}: {doctor["name"]}, floor {doctor["floor"]}, room {doctor["room"]}. Would you like to join the queue?'
            elif lang=='ru-RU': reply=f'Для первичного осмотра: {doctor["specialty"]}, {doctor["name"]}, этаж {doctor["floor"]}, кабинет {doctor["room"]}. Записать вас в очередь?'
            else:
                reply=f'Dastlabki ko‘rik uchun {doctor["specialty"]}: {doctor["name"]}, {doctor["floor"]}-qavat, {doctor["room"]}.'
                reply+=' Qabul navbatiga yozilishni xohlaysizmi?'
            answer=result('doctor',prefix+reply,doctor=doctor)
            if first_aid: answer['sources']=self.sources(first_aid['source_ids'])
            return answer
        return None

    def system_context(self, include_directory=True):
        return ('Shifoxona faktlarini faqat shu bazadan oling. Telefon yo‘q bo‘lsa kiritilmagan deb ayting; uydirmang. '
                'is_demo=true bo‘lsa xarita va xonalar namunaviyligini ayting. Dorini mutlaqo zararsiz deb atamang, individual retsept yoki doza yozmang. '
                'Dori holati rasmiy O‘zbekiston reyestrida tekshiriladi. Shoshilinch belgida 103 va xodim, oddiy navbat emas. '
                +json.dumps(dict(name=self.config['name'],is_demo=self.config['is_demo'],robot_location=self.config['robot_location'],
                                 **({'doctors':self.config['doctors']} if include_directory else {})),ensure_ascii=False))
