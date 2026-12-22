"""Script d'évaluation automatisée du moteur RAG OrientaCM sur le jeu de référence (Golden Dataset)."""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.retriever_service import HybridRetriever, normalize_text, region_matches

DEFAULT_DATASET_PATH = ROOT / "tests" / "rag_golden_dataset.json"


def evaluate_retriever(
    retriever: HybridRetriever,
    dataset_path: Path = DEFAULT_DATASET_PATH,
    top_k: int = 6,
) -> dict[str, Any]:
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    passed_count = 0
    filter_violations_total = 0

    for case in cases:
        flt = case.get("filters") or {}
        t0 = time.perf_counter()
        hits = retriever.search(
            query=case["query"],
            top_k=top_k,
            doc_type=flt.get("doc_type"),
            region=flt.get("region"),
            ville=flt.get("ville"),
            diplome=flt.get("diplome"),
            langue=flt.get("langue"),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        combined_norm = normalize_text(
            " ".join(f"{h.get('title', '')} {h.get('text', '')}" for h in hits)
        )
        expected_kws = [normalize_text(k) for k in case.get("expected_keywords_any", [])]
        matched_kws = [k for k in expected_kws if k in combined_norm]

        expected_dts = set(case.get("expected_doc_types", []))
        doc_type_ok = not expected_dts or any(h.get("doc_type") in expected_dts for h in hits)
        min_hits_ok = len(hits) >= int(case.get("min_hits", 1))
        keyword_ok = not expected_kws or len(matched_kws) > 0

        # Vérifie l'absence de fuite inter-régionale quand un filtre région strict est actif
        strict_region = case.get("strict_region")
        region_leaks = 0
        if strict_region:
            for h in hits:
                cand_reg = str(h.get("metadata", {}).get("region", ""))
                if not region_matches(strict_region, cand_reg):
                    region_leaks += 1
        filter_violations_total += region_leaks

        passed = min_hits_ok and doc_type_ok and keyword_ok and region_leaks == 0
        if passed:
            passed_count += 1

        results.append({
            "id": case["id"],
            "category": case.get("category", ""),
            "passed": passed,
            "hits": len(hits),
            "matched_keywords": matched_kws,
            "doc_type_ok": doc_type_ok,
            "region_leaks": region_leaks,
            "latency_ms": round(elapsed_ms, 2),
        })

    total = len(cases)
    hit_rate = (passed_count / total) if total else 0.0
    sorted_lat = sorted(latencies_ms)
    p50 = statistics.median(sorted_lat) if sorted_lat else 0.0
    p95 = sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))] if sorted_lat else 0.0

    return {
        "backend": retriever.embedding_backend,
        "chromadb_active": bool(retriever.chroma_collection),
        "vector_count": retriever.vector_count,
        "total_cases": total,
        "passed_cases": passed_count,
        "hit_rate": round(hit_rate, 4),
        "filter_violations": filter_violations_total,
        "latency_p50_ms": round(p50, 2),
        "latency_p95_ms": round(p95, 2),
        "details": results,
    }


def main() -> int:
    use_chroma = "--bm25-only" not in sys.argv
    retriever = HybridRetriever(use_chromadb=use_chroma)
    report = evaluate_retriever(retriever)

    print("=" * 72)
    print(f"ÉVALUATION RAG OrientaCM — Backend: {report['backend']} (vecteurs: {report['vector_count']})")
    print("=" * 72)
    for item in report["details"]:
        status = "PASS" if item["passed"] else "FAIL"
        print(
            f"[{status}] {item['id']:<28} | hits={item['hits']} | "
            f"leaks={item['region_leaks']} | {item['latency_ms']:6.1f} ms | kw={item['matched_keywords'][:3]}"
        )
    print("-" * 72)
    print(
        f"Score global : {report['passed_cases']}/{report['total_cases']} "
        f"({report['hit_rate'] * 100:.1f}%) | Fuites filtres : {report['filter_violations']} | "
        f"Latence p50={report['latency_p50_ms']} ms, p95={report['latency_p95_ms']} ms"
    )
    return 0 if report["hit_rate"] >= 0.90 and report["filter_violations"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
