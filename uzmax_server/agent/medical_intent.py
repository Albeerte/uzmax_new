"""Turn-local Uzbek medical routing. The caller owns the per-patient context."""
import re

NOSE = r"\b(?:burn(?:im|i|ingiz|ing)|burun(?:im|i|ingiz)?)(?:dan|da|ni|ning|ga)?\b"
OTHER_SITE = r"\b(?:qol|oyoq|oyog|ogiz|ogz|quloq|qulog|tish|barmoq|barmog|yuz|lab|koz|tomog|tomoq|tizza|bosh|qorin|milk)(?:im|i|idan|dan|ga)\w*|\b(?:jarohat|yara|hayz|siydik|najas|qus|tupuk|yotal)\w*"
BLOOD = r"\b(?:qona(?:di|gan|y|sh|moq|b)|qon\s+(?:(?:juda )?kop )?(?:kel|ket|oq|chiq|bor|toxta)|qon\s*$)"
BURN = r"\b(?:burn(?:s|ed|ing)?|kuy(?:di|ib|gan|ish|dir|yap)\w*|qaynoq suv|ожог\w*)\b"
HEAD = r"\bbosh(?:im|ingiz|i)?\s+(?:\w+\s+){0,3}ogri"
PATTERNS = {
    "BREATHING_DIFFICULTY": r"\bnafas(?:im|i| olishim)? (?:juda )?(?:qisil|qisiy|yetishma|qiyin|ololma|ola olma)",
    "DIZZINESS": r"\bbosh(?:im|i)? aylan",
    "HEADACHE": HEAD,
    "FEVER": r"\b(?:isitma(?:m|si)?|haroratim|temperaturam)\s*(?:chiq|bor|kotar|baland|yuqori|qayta|\d|$)",
    "COUGH": r"\byotal(?:yap|ayap|moq|dim|im| bor|ib|$)",
    "NAUSEA": r"\bkong(?:lim|il|li) ayn",
}
QUESTIONS = {
    "active": "Hozir ham burningiz qonayaptimi yoki qonash to‘xtaganmi?",
    "duration": "Burun qonashi qancha davom etdi?",
    "side": "Qon bitta burun teshigidan keldimi yoki ikkalasidanmi?",
    "headache": "Hozir ham boshingiz og‘riyaptimi?",
    "fever": "Isitma qaytaladimi?",
    "weak": "Hozir boshingiz aylanyaptimi yoki kuchli holsizlik bormi?",
}
NASAL = {"NOSEBLEED", "ACTIVE_NOSEBLEED", "NASAL_CONGESTION", "NASAL_DISCHARGE", "NASAL_UNCLEAR"}
YES = {"ha", "xa", "aha", "aha albatta", "ha albatta", "ha bor", "bor", "albatta", "ha hozir ham", "hali ham"}
NO = {"yoq", "yoq hozir emas", "hozir yoq", "toxtadi", "yoq toxtadi", "toxtagan"}
STOPPED = r"\b(?:toxtadi|toxtagan\b|qonamay|qon kelmay|qon yoq)"
CONTINUING = r"\b(?:toxtamay|toxtamadi|toxtagani yoq)"


def classify(q, context):
    """Input is apostrophe-normalized. Explicit new symptoms outrank old evidence."""
    q = re.sub(r"[,!?]+\s*", " ", q).strip(" .")
    symptoms = [name for name, pattern in PATTERNS.items() if re.search(pattern, q)]
    nose = bool(re.search(NOSE, q))
    blood = bool(re.search(BLOOD, q))
    prior = context.get("medical", {})
    prior_bleed = prior.get("intent") in {"NOSEBLEED", "ACTIVE_NOSEBLEED"}
    # A short response such as "qonayapti" can answer the preceding nasal
    # clarification. Do not infer the site from unrelated or older turns.
    nasal_answer = prior.get("intent") == "NASAL_UNCLEAR" and bool(prior.get("next_question"))
    short_nasal = nasal_answer and not re.search(OTHER_SITE, q) and len(q.split()) <= 8
    follow = context.get("nose_question")
    stopped = bool(re.search(STOPPED, q))
    continuing = bool(re.search(CONTINUING, q))
    active = bool(re.search(r"\b(?:qonaya[pb]|qonamoqda|qon (?:kel|ket|oq|chiq)(?:a?ya[pb]|moqda)|toxtamay)", q))
    if re.search(r"\b(?:qonamadi|qonamagan|qonash yoq)\b", q):
        blood = False
    if (nose and blood) or "nosebleed" in q or (short_nasal and (blood or continuing)) or (
            prior_bleed and (blood or continuing) and not re.search(OTHER_SITE, q)):
        if not stopped and (active or continuing or "hozir" in q or "hali ham" in q):
            return "ACTIVE_NOSEBLEED"
        return "NOSEBLEED"
    if re.search(BURN, q):
        return "BURN_INJURY"
    if short_nasal and re.search(r"\b(?:rangi|qoray|tusi)", q):
        return "NASAL_COLOR_CHANGE"
    if (nose or short_nasal) and re.search(r"\b(?:bit|tiqil|dimlan)", q):
        return "NASAL_CONGESTION"
    if (nose or short_nasal) and re.search(r"\b(?:suv|suyuqlik|oqyap|oqayap|oqmoqda|shilimshiq)", q):
        return "NASAL_DISCHARGE"
    if prior_bleed and (follow or prior.get("currently_active") is True):
        if re.search(r"\b(?:holsiz|boshimni ur|zarbadan|boshimga zarba|kop qon|qon kop|qon juda kop)", q):
            return prior["intent"]
        if stopped or (follow and q in YES | NO) or re.search(
                r"\b(?:daqiqa|minut|bitta|ikkala|ikkovi|bir tomon|chapdan|ongdan)|\w+ soat\b", q):
            if not (symptoms and not stopped):
                if follow == "active" and q in YES:
                    return "ACTIVE_NOSEBLEED"
                return "ACTIVE_NOSEBLEED" if prior.get("currently_active") is True and not stopped else "NOSEBLEED"
        if "DIZZINESS" in symptoms or "BREATHING_DIFFICULTY" in symptoms:
            return prior["intent"]
    if symptoms:
        return symptoms[0]
    if nose and not re.search(r"\b(?:lor|xona|navbat|telefon|doktor|shifokor)", q):
        return "NASAL_UNCLEAR"
    return None


def condition(intent):
    return {"ACTIVE_NOSEBLEED": "nosebleed", "BURN_INJURY": "burn_injury"}.get(intent, (intent or "").lower())


def describe(q, context, intent, duration):
    prior = context.get("medical", {})
    topic = condition(intent)
    history = list(prior.get("context_symptoms", []))
    for name in [topic] + [k.lower() for k, v in PATTERNS.items() if re.search(v, q)]:
        if name not in history and name != "nasal_unclear":
            history.append(name)
    onset = "unknown"
    if duration and re.search(r"\b(?:oldin|avval)\b", q):
        suffix = "s" if duration["count"] != 1 else ""
        onset = f"{duration['count']}_{duration['unit']}{suffix}_ago"
    elif "kecha" in q:
        onset = "yesterday"
    elif "bugun" in q:
        onset = "today"
    elif topic == condition(prior.get("intent")):
        onset = prior.get("onset", "unknown")
    return dict(intent=intent, symptom="nose_bleeding" if topic == "nosebleed" else topic,
                context_symptoms=history, onset=onset, currently_active="unknown",
                severity="severe" if re.search(r"\b(?:qattiq|juda kuchli|kop qon)", q) else "unknown",
                emergency_check=True, next_action="ASK_CLARIFYING_QUESTION", next_question=None,
                department="ENT" if intent in NASAL else "general",
                # Rule specificity, not a calibrated clinical probability.
                confidence=0.5 if intent == "NASAL_UNCLEAR" else 0.95)


def short_followup(q, prior, duration):
    """Consume only a short answer to the last question, never an unrelated request."""
    q = q.strip(" .?!,")
    intent = prior.get("intent")
    meta = dict(prior, next_question=None, next_action="CLINICAL_REVIEW")
    if intent == "FEVER" and re.fullmatch(r"\d{2}(?:[,.]\d+)?(?: daraja|°c?)?", q):
        meta["temperature_report"] = q
        reply = "Haroratingizni qayd etdim."
    elif intent == "DIZZINESS" and q in YES | NO:
        meta["currently_active"] = q in YES
        reply = "Bosh aylanishi haqidagi javobingizni tushundim."
    elif intent in {"NASAL_CONGESTION", "NASAL_DISCHARGE", "COUGH", "NAUSEA"} and (
            (duration and len(q.split()) <= 4) or q in {"kechadan beri", "bugundan", "ertalabdan"}):
        meta["duration"] = duration or q
        reply = "Shikoyat qancha davom etganini tushundim."
    else:
        return None
    doctor = "LOR shifokoriga" if intent in NASAL else "terapevtga"
    return meta, reply + " Ko‘rik uchun " + doctor + " murojaat qiling."


def nose_reply(q, context, meta, duration, card):
    q = re.sub(r"[,!?]+\s*", " ", q).strip(" .")
    previous = context.get("medical", {})
    stage = context.pop("nose_question", None)
    new_episode = "yana" in q or "takror" in q
    if new_episode or condition(previous.get("intent")) != "nosebleed":
        context["nose_details"] = {}
    facts = context.setdefault("nose_details", {})
    if new_episode:
        facts["recurrent"] = True
    active = meta["intent"] == "ACTIVE_NOSEBLEED"
    stopped = bool(re.search(STOPPED, q)) or (stage == "active" and q in NO)
    if active:
        facts["active"] = True
    elif stopped:
        facts["active"] = False
    if duration and not re.search(r"\b(?:oldin|avval)\b", q):
        factor = {"minute": 1, "hour": 60, "day": 1440, "week": 10080}.get(duration["unit"])
        if factor:
            facts["minutes"] = duration["count"] * factor
    if stage == "side" or "teshigi" in q or "ikkalasi" in q:
        if re.search(r"\b(?:ikkala|ikkovi)", q):
            facts["side"] = "both"
        elif re.search(r"\b(?:bitta|bir tomon|chapdan|ongdan)", q):
            facts["side"] = "one"
    if stage in {"headache", "fever", "weak"} and q in YES | NO:
        facts[stage] = q in YES
    meta["currently_active"] = facts.get("active", "unknown")
    risk = bool(re.search(r"\b(?:boshim aylan|holsiz|nafasim qisil|kop qon|qon (?:juda )?kop|qattiq qon|"
                          r"toxtamay|boshimni ur|zarbadan|qon qus|boshimga zarba)", q))
    risk = risk or bool(re.search(PATTERNS["BREATHING_DIFFICULTY"], q) or re.search(CONTINUING, q))
    if risk or facts.get("weak") or (active and facts.get("minutes", 0) >= 15):
        meta.update(next_action="EMERGENCY", department="emergency")
        return "Burun qonashi bilan xavfli belgi bor. Darhol yoningizdagi xodimni chaqiring yoki 103 ga qo‘ng‘iroq qiling."
    if active:
        stage = None if "minutes" in facts else "duration"
        reply = " ".join(card["steps"] + card["avoid"])
        meta["next_action"] = "FIRST_AID"
    elif facts.get("active") is False:
        stages = ["duration", "side"]
        stages.extend(s for s in ("headache", "fever") if s in meta["context_symptoms"])
        stages.append("weak")
        stage = next((s for s in stages if ("minutes" if s == "duration" else s) not in facts), None)
        reply = "Burun qonashi to‘xtaganini tushundim." if stopped else "Tushundim."
        if not stage:
            reply = "Burun qonashi haqida shifokorga ayting."
            meta["next_action"] = "CLINICAL_REVIEW"
    else:
        stage = "active"
        when = re.search(r"\b(?:\d+|\w+) (?:kun|hafta|oy|soat|daqiqa) (?:oldin|avval)\b|\bkecha\b", q)
        reply = ((when[0].capitalize() + " ") if when else "") + ("yana " if new_episode else "") + "burningiz qonagan ekan."
        reply = reply[0].upper() + reply[1:]
        prior = previous.get("context_symptoms", [])
        if "headache" in prior and "fever" in prior:
            reply += " Avval bosh og‘rig‘i va isitma haqida ham aytgandingiz."
    if facts.get("recurrent") and not active and (not stage or (
            "headache" in meta["context_symptoms"] and not facts.get("review_advised"))):
        reply += " Qonash takrorlangani uchun bugun shifokorga ko‘rining."
        facts["review_advised"] = True
    if stage:
        context["nose_question"] = stage
        question = "Qonash necha daqiqadan beri davom etyapti?" if active else QUESTIONS[stage]
        meta["next_question"] = question
        reply += " " + question
    return reply


def valid_reply(meta, answer):
    """Fail closed on conflicting treatment or first-aid reference, before chat and TTS."""
    text = answer.get("reply", "").lower()
    card = answer.get("first_aid") or {}
    if meta["intent"] in NASAL:
        if re.search(r"kuy(?:ish|gan|dir)|termik|oqar suv|soviting|scald|\bburn\b|ожог", text):
            return False
        if card.get("id") not in (None, "nosebleed"):
            return False
        if any(s.get("id") in ("burns", "bleeding") for s in answer.get("sources", [])):
            return False
        question = meta.get("next_question")
        if question and question.lower() not in text:
            return False
        return bool(re.search(r"burun|burni|qon|nose|нос", text)) or question in QUESTIONS.values()
    if answer.get("intent") == "emergency":
        return True
    if meta["intent"] == "BURN_INJURY":
        return card.get("id") in (None, "burns") and bool(re.search(r"kuy|issiqlik|\bburn(?:s|ed|ing)?\b|ожог", text))
    if meta["intent"] == "HEADACHE" and answer.get("intent") in {"first_aid", "symptom_followup"}:
        return card.get("id") in (None, "headache") and bool(re.search(r"bosh|og.ri|head|голов", text))
    return True
