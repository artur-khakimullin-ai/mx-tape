# server.py — Лёгкий координатор mx-tape на базе модульного ядра core_semantics.py
import hashlib
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from core_semantics import QuintupletIndex, extract_quintuplets
DB_FILE = "mx_tape_registry.json"
STOP_WORDS = {"экстремизм", "суицид", "наркотики", "терроризм"}
SEMANTIC_INDEX = QuintupletIndex()
SWARM_PEERS = {}
SWARM_SIGNALS = []
def quintuplet_similarity(q_list_a, q_list_b):
    if not q_list_a or not q_list_b:
        return 0.0
    set_a = {tuple(x["q"]) for x in q_list_a} | {tuple(x["t"]) for x in q_list_a}
    set_b = {tuple(x["q"]) for x in q_list_b} | {tuple(x["t"]) for x in q_list_b}
    return round(len(set_a & set_b) / max(1, min(len(set_a), len(set_b))), 3)
def load_db():
    if not os.path.exists(DB_FILE):
        return {"phantoms": {}, "events": {}, "reports": {}, "blocked": [], "verified": {}}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("verified", {})
    return data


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
            q_nodes = extract_quintuplets(title + ". " + text)
            bridges = []
            for k, item in db["phantoms"].items():
                if k not in db["blocked"] and item.get("quintuplets"):
                    sim = quintuplet_similarity(q_nodes, item["quintuplets"])
                    if sim >= 0.15:
                        bridges.append({"id": k, "title": item["title"], "score": sim})
            bridges.sort(key=lambda x: x["score"], reverse=True)
            pid = "ph_" + str(int(time.time() * 1000))
            db["phantoms"][pid] = {
                "id": pid,
                "author": str(body.get("author", "MX-ID"))[:60],
                "title": title,
                "preview": text[:160],
                "fullText": text,
                "phantomUrl": body.get("phantomUrl", ""),
                "sparks": int(body.get("sparks", 0)),
                "quintuplets": q_nodes,
                "bridges": bridges[:3],
                "ts": int(time.time())
            }
            save_db(db)
            self._send_json(200, {"ok": True, "id": pid, "bridges": bridges[:3]})

        elif self.path == "/api/search":
            query = str(body.get("query", ""))[:300]
            q_query = extract_quintuplets(query)
            results = []
            for k, item in db["phantoms"].items():
                if k in db["blocked"]:
                    continue
                sim = quintuplet_similarity(q_query, item.get("quintuplets", []))
                if sim > 0 or query.lower() in (item["title"] + " " + item["fullText"]).lower():
                    results.append({"id": k, "title": item["title"], "preview": item["preview"], "score": sim})
            results.sort(key=lambda x: x["score"], reverse=True)
            self._send_json(200, {"ok": True, "results": results[:15]})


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
        elif self.path == "/api/verify":
            digits = "".join(ch for ch in str(body.get("phone", "")) if ch.isdigit())
            peer = str(body.get("peerId", ""))[:32]
            if len(digits) < 11 or not digits.startswith(("7", "8")) or not peer:
                self._send_json(400, {"error": "invalid_ru_phone"})
                return
            norm_phone = "7" + digits[1:]
            ph_hash = hashlib.sha256(norm_phone.encode("utf-8")).hexdigest()
            masked = "+7***" + norm_phone[-4:]
            db["verified"][peer] = {"hash": ph_hash, "masked": masked, "ts": int(time.time())}
            save_db(db)
            self._send_json(200, {"ok": True, "peerId": peer, "masked": masked})
        elif self.path == "/api/swarm_signal":
            now = time.time()
            peer = str(body.get("peerId", ""))[:32]
            cell = str(body.get("geoCell", "UFA-00"))[:32]
            if peer not in db["verified"]:
                self._send_json(403, {"error": "verification_required_149fz"})
                return
            if peer:
                SWARM_PEERS[peer] = {
                    "peerId": peer, "geoCell": cell,
                    "ratio": float(body.get("ratio", 1.0)),
                    "isRelay": bool(body.get("isRelay", False)), "ts": now
                }
            if body.get("signal"):
                SWARM_SIGNALS.append({"from": peer, "to": str(body.get("to", "")), "geoCell": cell, "signal": body["signal"], "ts": now})

            SWARM_SIGNALS[:] = [s for s in SWARM_SIGNALS if now - s["ts"] < 60]
            relays = [p for p in SWARM_PEERS.values() if now - p["ts"] < 90 and p["geoCell"] == cell]
            relays.sort(key=lambda x: (x["isRelay"], x["ratio"]), reverse=True)
            inbox = [s for s in SWARM_SIGNALS if s["to"] == peer or (not s["to"] and s["geoCell"] == cell and s["from"] != peer)]
            self._send_json(200, {"ok": True, "relays": relays[:10], "inbox": inbox[-10:]})
        else:
            self._send_json(404, {"error": "not_found"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"MX-Tape Coordinator started on 0.0.0.0:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), MXTapeHandler).serve_forever()

