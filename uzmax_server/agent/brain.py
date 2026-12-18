"""Connect RoboMed's chat entry point to the local knowledge brain."""
import uuid
import httpx
from .local_config import loopback_url


class BrainClient:
    def __init__(self, url):
        self.http = httpx.AsyncClient(base_url=loopback_url(url), trust_env=False, timeout=180)
        self.user_id = None
        self.patient_name = None
        self.language = "uz"
        self.last_result = None
        self.new_session()

    def new_session(self):
        self.session_id = uuid.uuid4().hex
        self.last_result = None

    def set_identity(self, person, language):
        user_id = person.get("person_id") if person else None
        if self.user_id != user_id:
            self.new_session()
        self.user_id = user_id
        self.patient_name = (person.get("full_name") or " ".join(
            str(person.get(key) or "") for key in ["first_name", "last_name"]).strip()) if person else None
        self.language = language.split("-")[0]

    async def stream(self, messages):
        question = next((message["content"] for message in reversed(messages) if message.get("role") == "user"), "")
        self.last_result = None
        response = await self.http.post("/brain/chat", json={"message": question,
            "session_id": self.session_id, "user_id": self.user_id,
            "patient_name": self.patient_name, "language": self.language})
        response.raise_for_status()
        self.last_result = response.json()
        answer = self.last_result["answer"]
        labels = self.last_result.get("source_labels") or []
        if labels:
            label = {"uz": "Manba", "ru": "Источник", "en": "Source"}[self.language]
            answer += " " + label + ". " + ". ".join(labels) + "."
        yield answer

    async def close(self):
        await self.http.aclose()
