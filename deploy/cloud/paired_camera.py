"""Pair a browser with the local patient kiosk. Tunnel only the gateway port."""
import argparse
import asyncio
import io
import json
import secrets
import time
from contextlib import suppress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
import uvicorn
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, Response
from websockets.asyncio.client import connect

COOKIE = "__Host-robomed-device"
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
           "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"}
READS = {"/", "/health", "/api/hospital", "/api/hospital/route", "/api/medicines",
         "/api/doctor/directory", "/api/doctor/queue", "/static/viewport.css",
         "/static/hospital.css", "/static/hospital.js", "/static/voice-gate.js"}
POSTS = {"/api/faces/detect", "/api/faces/identify-local", "/api/doctor/route"}
GUEST_MESSAGES = {"set_settings", "set_language", "start_speech", "end_speech",
                  "text_message", "cancel_speech", "interrupt"}
PAIRED_MESSAGES = GUEST_MESSAGES | {"person_left", "start_registration", "cancel_registration"}
UPSTREAM_HEADERS = {"host": "robomed-public.local"}
PAIR = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RoboMed · Face ID</title><style>body{font:18px system-ui;margin:12vh auto;
padding:24px;max-width:460px;color:#19334d}button{background:#174dbc;color:white;
padding:14px 24px;border:none;border-radius:12px;font:inherit}</style>
<h2>RoboMed · Face ID</h2><p id="note">Bu qurilmani RoboMed serveriga ulang.
Kamerani yoqsangiz, yuz tasvirlari ro‘yxatdan o‘tish va tanish uchun robotga yuboriladi.</p>
<button id="pair">Ulanish</button><script>
const code=location.hash.slice(1);
history.replaceState(null,'','/pair');
const button=document.querySelector('#pair');
button.onclick=async()=>{
  button.disabled=true;
  try {
    const r=await fetch('/pair',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({code})});
    if(r.ok){location.replace('/?view=camera');return;}
    document.querySelector('#note').textContent='RoboMed kompyuteridan yangi QR kod oling.';
  } catch {button.disabled=false;}
};
</script>"""


@dataclass
class Device:
    expires: float
    samples: dict = field(default_factory=dict)
    persons: set = field(default_factory=set)

    def filter_face(self, face):
        # Keep the disk path and vector on the server. The existing client
        # groups frames by snapshot_path, so give it an opaque reference.
        path = face.pop("snapshot_path", None)
        embedding = face.pop("embedding", None)
        person = face.pop("person", None)
        if face.get("status") == "known" and person and person.get("person_id"):
            self.persons.add(person["person_id"])
            face["person"] = {k: person.get(k) for k in
                              ("person_id", "full_name", "first_name", "last_name", "score")}
        elif face.get("status") == "unknown" and path:
            ref = secrets.token_urlsafe(24)
            if len(self.samples) >= 256:
                self.samples.pop(next(iter(self.samples)))
            self.samples[ref] = {"snapshot_path": path, "embedding": embedding,
                                 "quality": face.get("quality", {})}
            face["snapshot_path"] = ref

    def identity(self, message):
        person = message.get("person") or {}
        if person:
            pid = person.get("person_id")
            if pid in self.persons:
                return {"type": "face_identity", "person": {"person_id": pid}}
            return None
        pending = message.get("pending_registration") or {}
        samples = [self.samples.get(s.get("snapshot_path")) for s in pending.get("samples", [])[:3]]
        if samples and all(samples):
            return {"type": "face_identity", "registration_id": message.get("registration_id"),
                    "pending_registration": {"samples": samples}}
        return None


def kiosk_html(page):
    return page.replace("</head>", """<meta name="robomed-paired" content="1">
<style>
#tab-settings,#tab-patients,#tab-robot,#face-reset-btn,.thermal-card,
#page-hospital .admin-only,.queue-actions button{display:none!important}
.camera-card .card-head{flex-wrap:wrap;gap:6px}
#face-badge{max-width:130px;overflow:hidden;text-overflow:ellipsis}
#face-video,#face-canvas{object-fit:contain}
</style></head>""", 1)


class Gateway:
    def __init__(self, origin, kiosk=1324, demo=None):
        url = urlsplit(origin)
        if url.scheme != "https" or origin != "https://" + str(url.hostname):
            raise ValueError("Expected an HTTPS origin without a path")
        if demo == kiosk or 1329 in (kiosk, demo):
            raise ValueError("The kiosk, pairing and guest servers must be separate.")
        self.origin = origin
        self.kiosk, self.demo = kiosk, demo
        self.codes, self.devices = {}, {}
        self.public = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.local = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.local.get("/")(self.invite)
        self.public.get("/pair")(lambda: HTMLResponse(PAIR, headers=HEADERS))
        self.public.post("/pair")(self.pair)
        self.public.post("/unpair")(self.unpair)
        self.public.websocket("/ws/chat")(self.chat)
        self.public.api_route("/{path:path}", methods=["GET", "POST", "HEAD"])(self.forward)

    def invite_code(self):
        now = time.monotonic()
        self.codes = {c: end for c, end in self.codes.items() if end > now}
        self.devices = {c: d for c, d in self.devices.items() if d.expires > now}
        code = secrets.token_urlsafe(32)
        self.codes[code] = now + 600
        return code

    async def invite(self, request: Request):
        if (request.headers.get("host") != "127.0.0.1:1329"
                or request.headers.get("sec-fetch-dest", "document") != "document"
                or any(k in request.headers for k in ("forwarded", "x-forwarded-for", "x-forwarded-host"))):
            return Response(status_code=403)
        import qrcode
        import base64
        link = self.origin + "/pair#" + self.invite_code()
        image = io.BytesIO()
        qrcode.make(link).save(image, format="PNG")
        data = base64.b64encode(image.getvalue()).decode("ascii")
        return HTMLResponse(f"""<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RoboMed · Pair camera</title><style>body{{text-align:center;color:#19334d;
font:17px system-ui;margin:6vh auto;max-width:520px}}img{{width:min(380px,90vw);display:block;
margin:auto}}a{{display:inline-block;background:#164ac2;padding:14px 24px;color:white;
text-decoration:none;border-radius:12px}}</style><h2>RoboMed · Face ID</h2>
Telefon kamerasi bilan QR kodni skanerlang.
<img alt="Pair this device" src="data:image/png;base64,{data}">
<a href="{link}">Shu qurilmada ochish</a>
<p>Bir martalik kod 10 daqiqa amal qiladi. Boshqa qurilma uchun sahifani yangilang.
QR kodni faqat ishonchli qurilmada ishlating.</p>""", headers=HEADERS)

    def device(self, conn):
        key = conn.cookies.get(COOKIE)
        device = self.devices.get(key)
        if device and device.expires <= time.monotonic():
            self.devices.pop(key, None)
            return None
        return device

    async def pair(self, request: Request):
        if request.headers.get("origin") != self.origin:
            return Response(status_code=403)
        try:
            code = (await request.json())["code"]
        except (ValueError, KeyError, TypeError):
            return Response(status_code=400)
        if not isinstance(code, str) or self.codes.pop(code, 0) <= time.monotonic():
            return Response(status_code=403)
        token = secrets.token_urlsafe(32)
        self.devices[token] = Device(time.monotonic() + 28800)
        response = Response(status_code=204, headers=HEADERS)
        response.set_cookie(COOKIE, token, max_age=28800, secure=True, httponly=True, samesite="strict")
        return response

    async def unpair(self, request: Request):
        if request.headers.get("origin") != self.origin:
            return Response(status_code=403)
        self.devices.pop(request.cookies.get(COOKIE), None)
        response = Response(status_code=204, headers=HEADERS)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return response

    async def forward(self, request: Request, path: str):
        path = "/" + path
        device = self.device(request)
        port = self.kiosk if device else self.demo
        post = request.method == "POST"
        if not device and path in POSTS:
            return Response(status_code=401)
        if not port or (post and (path not in POSTS or request.headers.get("origin") != self.origin)) or (not post and path not in READS):
            return Response(status_code=403)
        body = bytearray()
        if post:
            async for block in request.stream():
                if len(body) + len(block) > 2_000_000:
                    return Response(status_code=413)
                body.extend(block)
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=35) as client:
                result = await client.request(request.method, f"http://127.0.0.1:{port}{path}",
                                              params=request.query_params, content=bytes(body),
                                              headers={**UPSTREAM_HEADERS, "content-type": "application/json"})
        except httpx.HTTPError:
            return Response(status_code=502)
        if result.status_code != 200 or request.method == "HEAD":
            return Response(status_code=result.status_code)
        if device and path == "/":
            return HTMLResponse(kiosk_html(result.text), headers=HEADERS)
        if path == "/api/faces/identify-local":
            payload = result.json()
            for face in payload.get("faces", []):
                device.filter_face(face)
            return JSONResponse(payload, headers=HEADERS)
        return Response(result.content, headers={**HEADERS, "Content-Type": result.headers["content-type"]})

    async def chat(self, websocket: WebSocket):
        device = self.device(websocket)
        port = self.kiosk if device else self.demo
        if not port or websocket.headers.get("origin") != self.origin:
            return await websocket.close(code=1008)
        await websocket.accept()
        async with connect(f"ws://127.0.0.1:{port}/ws/chat", origin=self.origin,
                           max_size=4_194_304) as server:
            async def upload():
                while True:
                    frame = await websocket.receive()
                    if frame["type"] == "websocket.disconnect" or self.device(websocket) is not device:
                        return
                    if frame.get("bytes") is not None:
                        await server.send(frame["bytes"])
                        continue
                    data = json.loads(frame["text"])
                    kind = data.get("type")
                    if device and kind == "face_identity":
                        data = device.identity(data)
                        if not data:
                            continue
                    elif kind not in (PAIRED_MESSAGES if device else GUEST_MESSAGES):
                        continue
                    await server.send(json.dumps(data))

            async def download():
                async for frame in server:
                    if self.device(websocket) is not device:
                        return
                    if isinstance(frame, bytes):
                        await websocket.send_bytes(frame)
                    else:
                        await websocket.send_text(frame)

            tasks = [asyncio.create_task(fn()) for fn in (upload, download)]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if websocket.client_state.name == "CONNECTED":
                    with suppress(RuntimeError, OSError):
                        await websocket.close()


async def run(args):
    gateway = Gateway(args.origin, args.kiosk, args.demo)

    async def serve(app, port):
        config = uvicorn.Config(app, host="127.0.0.1", port=port, proxy_headers=False,
                                access_log=False, log_level="warning", ws_max_size=262144)
        await uvicorn.Server(config).serve()

    await asyncio.gather(serve(gateway.local, 1329), serve(gateway.public, args.port))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", required=True)
    parser.add_argument("--kiosk", type=int, default=1324)
    parser.add_argument("--demo", type=int)
    parser.add_argument("--port", type=int, default=1327)
    asyncio.run(run(parser.parse_args()))
