# core_semantics.py — Детерминированное ядро триплетов и квинтуплетов (mx-tape / MX-Memory)
import re
from collections import defaultdict

LOC_MARKERS = {"в", "на", "под", "у", "над", "внутри", "около", "уфа", "уфе", "москва", "город", "река"}
TIME_MARKERS = {"когда", "при", "если", "после", "до", "ночью", "вечером", "век", "века", "режим", "2077"}
SYNONYMS = {
    "задвижк": "клапан", "вентил": "клапан", "затвор": "клапан",
    "перекрыва": "блокир", "отсека": "блокир",
    "магистрал": "трубопровод", "лини": "трубопровод",
    "паден": "снижен", "давлен": "напор",
    "свод": "подземел", "галере": "подземел", "тоннел": "подземел", "ход": "подземел"
}

def normalize_token(word):
    w = re.sub(r"[^а-яёa-z0-9-]", "", word.lower())
    stem = re.sub(r"(ами|ями|ого|ему|ыми|ими|овать|евать|ать|ять|ить|еть|ов|ев|ей|ий|ый|ой|ая|яя|ое|ее|ые|ие|ом|ем|ам|ям|ах|ях|у|ю|а|я|о|е|и|ы)$", "", w)
    return SYNONYMS.get(stem, stem)

def extract_quintuplets(text):
    sentences = [s.strip() for s in re.split(r"[.!?;\n]+", text) if len(s.strip()) > 6]
    nodes = []
    for s in sentences[:15]:
        raw = [re.sub(r"[^а-яёa-z0-9-]", "", w.lower()) for w in s.split()]
        words = [w for w in raw if len(w) > 1]
        if len(words) < 3:
            continue
        subj, pred, obj = normalize_token(words[0]), normalize_token(words[1]), normalize_token(words[2])
        loc = next((normalize_token(words[i + 1]) for i in range(len(words) - 1) if words[i] in LOC_MARKERS), "общий")
        ctx = next((normalize_token(words[i + 1]) for i in range(len(words) - 1) if words[i] in TIME_MARKERS), "базовый")
        nodes.append({"t": (subj, pred, obj), "q": (subj, pred, obj, loc, ctx)})
    return nodes

class QuintupletIndex:
    def __init__(self):
        self.q_map = defaultdict(set)
        self.t_map = defaultdict(set)
        self.docs = {}

    def add_doc(self, doc_id, text, meta=None):
        nodes = extract_quintuplets(text)
        self.docs[doc_id] = {"nodes": nodes, "meta": meta or {}}
        for n in nodes:
            self.q_map[n["q"]].add(doc_id)
            self.t_map[n["t"]].add(doc_id)
        return nodes

    def search(self, query, limit=10):
        q_nodes = extract_quintuplets(query)
        scores = defaultdict(float)
        for n in q_nodes:
            for did in self.q_map.get(n["q"], ()):
                scores[did] += 1.0
            for did in self.t_map.get(n["t"], ()):
                scores[did] += 0.5
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:limit]
        return [{"id": did, "score": round(sc, 3), **self.docs[did]["meta"]} for did, sc in ranked]
