# test_benchmark.py — Автотесты и краш-тест на 10 000 документов (mx-tape / MX-Memory)
import random
import time
import unittest
from core_semantics import QuintupletIndex, extract_quintuplets

class TestQuintupletEngine(unittest.TestCase):
    def test_synonym_and_context_extraction(self):
        nodes = extract_quintuplets("Задвижка отсекает магистраль в Уфе при снижении напора.")
        self.assertTrue(len(nodes) >= 1)
        self.assertEqual(nodes[0]["q"], ("клапан", "блокир", "трубопровод", "уф", "снижен"))

    def test_crash_benchmark_10k_docs(self):
        idx = QuintupletIndex()
        target_ids = set()
        subjects = ["клапан", "задвижка", "вентиль", "затвор"]
        verbs = ["перекрывает", "отсекает", "блокирует"]
        objs = ["магистраль", "трубопровод", "линию"]
        noise_subjects = ["насос", "датчик", "турбина", "фильтр", "модуль"]

        for i in range(10000):
            if i % 200 == 0:
                doc = f"{random.choice(subjects)} {random.choice(verbs)} {random.choice(objs)} в Уфе при падении давления."
                target_ids.add(f"doc_{i}")
            else:
                doc = f"{random.choice(noise_subjects)} работает в городе ночью в базовом режиме №{i}."
            idx.add_doc(f"doc_{i}", doc, {"title": f"Документ {i}"})

        t0 = time.perf_counter()
        results = idx.search("Затвор блокирует трубопровод в Уфе при снижении напора.", limit=100)
        latency_ms = (time.perf_counter() - t0) * 1000

        found_ids = {r["id"] for r in results}
        tp = len(found_ids & target_ids)
        precision = tp / max(1, len(found_ids))
        recall = tp / max(1, len(target_ids))

        print(f"\n[CRASH-TEST 10 000 DOCS] Precision: {precision:.1%}, Recall: {recall:.1%}, Latency: {latency_ms:.3f} ms")
        self.assertEqual(precision, 1.0)
        self.assertEqual(recall, 1.0)
        self.assertLess(latency_ms, 5.0)

if __name__ == "__main__":
    unittest.main()
