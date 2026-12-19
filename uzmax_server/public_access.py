"""Anonymous public entry point with local-only administrative operations."""

import argparse
import ipaddress
import json
from urllib.parse import urlsplit

PUBLIC_ORIGIN_HOST = "robomed-public.local"
FORWARDING_HEADERS = {
    b"forwarded", b"x-forwarded-for", b"x-forwarded-host", b"x-forwarded-proto",
    b"cf-ray", b"cf-connecting-ip", b"true-client-ip",
}
PUBLIC_READS = {
    "/", "/health", "/api/doctor/directory", "/api/doctor/queue",
    "/api/thermal", "/api/thermal/state",
    "/api/hospital", "/api/hospital/route", "/api/medicines",
}
PUBLIC_POSTS = {
    "/api/faces/detect", "/api/faces/identify-local", "/api/faces/identify",
    "/api/doctor/route",
}
PUBLIC_WEBSOCKETS = {"/ws/chat", "/ws/thermal"}
QUEUE_FIELDS = {
    "id", "date", "status", "queue_number", "doctor_id", "doctor_name",
    "specialty", "room", "patients_ahead", "estimated_wait_minutes",
    "estimated_wait_text",
}
SUMMARY_FIELDS = {
    "doctor_id", "doctor_name", "specialty", "room", "waiting",
    "total_today", "estimated_wait_minutes",
}


def is_local_operator(scope):
    headers = {key.lower(): value for key, value in scope.get("headers", [])}
    host = headers.get(b"host", b"").decode("latin-1").split(":", 1)[0].lower()
    if host == PUBLIC_ORIGIN_HOST or FORWARDING_HEADERS.intersection(headers):
        return False
    try:
        # A foreign web page must not gain local-administrator access by asking
        # the operator's browser to fetch localhost (the main app allows CORS).
        if b"origin" in headers:
            origin = urlsplit(headers[b"origin"].decode("latin-1"))
            if origin.scheme not in {"http", "https"} or not ipaddress.ip_address(origin.hostname).is_loopback:
                return False
            origin_port = origin.port or (443 if origin.scheme == "https" else 80)
            if origin_port != scope.get("server", (None, None))[1]:
                return False
        return ipaddress.ip_address(scope["client"][0]).is_loopback
    except (KeyError, IndexError, ValueError, TypeError):
        return False


def anonymous_queue(payload):
    def public_item(item):
        return {key: value for key, value in (item or {}).items() if key in QUEUE_FIELDS}

    summary = payload.get("summary") or {}
    by_doctor = []
    for doctor in summary.get("by_doctor", []):
        clean = {key: value for key, value in doctor.items() if key in SUMMARY_FIELDS}
        clean["next_patient"] = public_item(doctor["next_patient"]) if doctor.get("next_patient") else None
        by_doctor.append(clean)
    return {
        "ok": bool(payload.get("ok")),
        "queue": [public_item(item) for item in payload.get("queue", [])],
        "summary": {
            "total_waiting": summary.get("total_waiting", 0),
            "total_today": summary.get("total_today", 0),
            "by_doctor": by_doctor,
        },
    }


async def json_response(send, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    await send({
        "type": "http.response.start", "status": status,
        "headers": [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"),
            (b"x-robomed-public", b"anonymous"),
        ],
    })
    await send({"type": "http.response.body", "body": body})


class PublicAccess:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind not in {"http", "websocket"} or is_local_operator(scope):
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        if kind == "websocket":
            if path not in PUBLIC_WEBSOCKETS:
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)

        method = scope.get("method", "GET")
        allowed = (
            method in {"GET", "HEAD"} and (path in PUBLIC_READS or path.startswith("/static/"))
        ) or (method == "POST" and path in PUBLIC_POSTS)
        if not allowed:
            return await json_response(send, 403, {
                "ok": False,
                "message": "This operation is available only on the server computer.",
            })

        # The dashboard needs queue totals, but public visitors must not receive
        # names, phone numbers, complaints or patient identifiers from that list.
        if path == "/api/doctor/queue" and method == "GET":
            response = {}
            body = bytearray()

            async def collect(message):
                if message["type"] == "http.response.start":
                    response["status"] = message["status"]
                elif message["type"] == "http.response.body":
                    body.extend(message.get("body", b""))

            await self.app(scope, receive, collect)
            try:
                payload = anonymous_queue(json.loads(body))
            except (ValueError, TypeError, AttributeError):
                return await json_response(send, 503, {"ok": False, "message": "Queue unavailable"})
            return await json_response(send, response.get("status", 200), payload)

        return await self.app(scope, receive, send)


def main():
    parser = argparse.ArgumentParser(description="Run RoboMed with anonymous public access")
    parser.add_argument("--port", type=int, default=1324)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    import uvicorn
    from main import app

    uvicorn.run(PublicAccess(app), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
