# server.py — Лёгкий координатор mx-tape для российского VPS (152-ФЗ / РКН)
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB_FILE = "mx_tape_registry.json"
STOP_WORDS = {"экстремизм", "суицид", "наркотики", "терроризм"}

def load_db():
    if not os.path.exists(DB_FILE):
        return {"phantoms": {}, "events": {}, "reports": {}, "blocked": []}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def check_text_safety(text):
    low = text.lower()
    for w in STOP_WORDS:
        if w in low:
            return False
    return True

class MXTapeHandler(BaseHTTPRequestHandler):
    def _send_json(self, code, payload):
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def do_OPTIONS(self):
        self._send_json(200, {"ok": True})

    def do_GET(self):
        db = load_db()
        if self.path == "/api/feed":
            active = [
                v for k, v in db["phantoms"].items()
                if k not in db["blocked"]
            ]
            self._send_json(200, {"items": active[:30], "blocked_count": len(db["blocked"])})
        elif self.path == "/api/health":
            self._send_json(200, {"status": "ok", "ts": int(time.time())})
        else:
            self._send_json(404, {"error": "not_found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        db = load_db()

        if self.path == "/api/phantom":
            title = str(body.get("title", ""))[:140]
            text = str(body.get("fullText", ""))[:4000]
            if not check_text_safety(title + " " + text):
                self._send_json(403, {"error": "blocked_by_safety_filter"})
                return
            pid = "ph_" + str(int(time.time() * 1000))
            db["phantoms"][pid] = {
                "id": pid,
                "author": str(body.get("author", "MX-ID"))[:60],
                "title": title,
                "preview": text[:160],
                "fullText": text,
                "phantomUrl": body.get("phantomUrl", ""),
                "sparks": int(body.get("sparks", 0)),
                "ts": int(time.time())
            }
            save_db(db)
            self._send_json(200, {"ok": True, "id": pid})

        elif self.path == "/api/report":
            pid = str(body.get("id", ""))
            if pid:
                cnt = db["reports"].get(pid, 0) + 1
                db["reports"][pid] = cnt
                if cnt >= 3 and pid not in db["blocked"]:
                    db["blocked"].append(pid)
                save_db(db)
            self._send_json(200, {"ok": True, "reports": db["reports"].get(pid, 0)})

        elif self.path == "/api/event_pulse":
            ev_id = str(body.get("event_id", "ufa_1"))
            dwell = float(body.get("dwell_sec", 4.0))
            ev = db["events"].setdefault(ev_id, {"mentions": 0, "dwell_sum": 0.0})
            ev["mentions"] += 1
            ev["dwell_sum"] += dwell
            r_score = round((ev["mentions"] * 0.4) * (ev["dwell_sum"] / max(1, ev["mentions"]) / 3.5), 2)
            save_db(db)
            self._send_json(200, {"ok": True, "r_event": r_score, "triggered": r_score >= 2.5})
        else:
            self._send_json(404, {"error": "not_found"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"MX-Tape Coordinator started on 0.0.0.0:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), MXTapeHandler).serve_forever()

