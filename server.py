# server.py — Лёгкий координатор mx-tape с детерминированным ядром квинтуплетов (152-ФЗ / РКН)
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB_FILE = "mx_tape_registry.json"
STOP_WORDS = {"экстремизм", "суицид", "наркотики", "терроризм"}
LOC_MARKERS = {"в", "на", "под", "у", "над", "внутри", "около", "уфа", "уфе", "москва", "город"}
TIME_MARKERS = {"когда", "при", "если", "после", "до", "ночью", "вечером", "век", "века", "2077"}

def stem_ru(word):
    return re.sub(r"(ами|ями|ого|ему|ыми|ими|овать|евать|ать|ять|ить|еть|ов|ев|ей|ий|ый|ой|ая|яя|ое|ее|ые|ие|ом|ем|ам|ям|ах|ях|у|ю|а|я|о|е|и|ы)$", "", word.lower())

def extract_quintuplets(text):
    sentences = [s.strip() for s in re.split(r"[.!?;\n]+", text) if len(s.strip()) > 6]
    quintuplets = []
    for s in sentences[:12]:
        words = [re.sub(r"[^а-яёa-z0-9-]", "", w.lower()) for w in s.split()]
        words = [w for w in words if len(w) > 1]
        if len(words) < 3:
            continue
        subj, pred, obj = stem_ru(words[0]), stem_ru(words[1]), stem_ru(words[2])
        loc = next((stem_ru(words[i + 1]) for i in range(len(words) - 1) if words[i] in LOC_MARKERS), "общий_контур")
        ctx = next((stem_ru(words[i + 1]) for i in range(len(words) - 1) if words[i] in TIME_MARKERS), "базовый_режим")
        quintuplets.append({"t": [subj, pred, obj], "q": [subj, pred, obj, loc, ctx]})
    return quintuplets

def quintuplet_similarity(q_list_a, q_list_b):
    if not q_list_a or not q_list_b:
        return 0.0
    set_a = {tuple(x["q"]) for x in q_list_a} | {tuple(x["t"]) for x in q_list_a}
    set_b = {tuple(x["q"]) for x in q_list_b} | {tuple(x["t"]) for x in q_list_b}
    inter = len(set_a & set_b)
    return round(inter / max(1, min(len(set_a), len(set_b))), 3)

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
        else:
            self._send_json(404, {"error": "not_found"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print(f"MX-Tape Coordinator started on 0.0.0.0:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), MXTapeHandler).serve_forever()

