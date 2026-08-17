"""Builds site/index.html from data/results.json (+ verification.json + the
run log) via a Jinja2 template. Re-run any time the underlying data changes.

Usage: python site/build_site.py
"""

import json
import re
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE = ROOT / "site"

BLOCKER_BUCKETS = [
    ("contact sales / partnership", re.compile(r"sales|partner", re.I)),
    ("paid plan required", re.compile(r"paid|plan|tier|subscription", re.I)),
    ("admin / manual approval", re.compile(r"approval|admin|manual review", re.I)),
    ("no public API", re.compile(r"no public api|no api|not documented|private api", re.I)),
    ("thin / unclear docs", re.compile(r"thin|unclear|sparse|no docs|undocumented", re.I)),
]


def bucket_blocker(text: str) -> str:
    if not text or not text.strip():
        return None
    for label, pattern in BLOCKER_BUCKETS:
        if pattern.search(text):
            return label
    return "other"


def load_results() -> list[dict]:
    return json.loads((DATA / "results.json").read_text())


def load_verification() -> list[dict] | None:
    path = DATA / "verification.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def parse_run_log() -> dict:
    path = ROOT / "run_log" / "transcript_notes.md"
    if not path.exists():
        return {"composio_hit": 0, "web_search_used": 0, "low_confidence": 0, "hard_failure": 0}
    counts = Counter()
    for line in path.read_text().splitlines():
        m = re.search(r"\*\*\[(\w+)\]\*\*", line)
        if m:
            counts[m.group(1)] += 1
    return dict(counts)


def compute_patterns(results: list[dict]) -> dict:
    n = len(results)
    auth_counter = Counter()
    for r in results:
        for m in r["auth_methods"]:
            auth_counter[m] += 1

    self_serve_counter = Counter(r["self_serve"] for r in results)
    verdict_counter = Counter(r["buildability_verdict"] for r in results)

    blocker_counter = Counter()
    for r in results:
        bucket = bucket_blocker(r.get("blocker", ""))
        if bucket:
            blocker_counter[bucket] += 1

    by_category = {}
    for r in results:
        c = by_category.setdefault(r["category"], {"total": 0, "self_serve": 0, "gated": 0, "unknown": 0, "ready_today": 0})
        c["total"] += 1
        c[r["self_serve"]] += 1
        if r["buildability_verdict"] == "ready_today":
            c["ready_today"] += 1

    easy_wins = [r for r in results if r["buildability_verdict"] == "ready_today" and r["self_serve"] == "self_serve"]
    composio_covered = [r for r in results if r.get("composio_toolkit_slug")]
    avg_confidence = sum(r["confidence"] for r in results) / n if n else 0

    dominant_auth = auth_counter.most_common(1)[0] if auth_counter else ("n/a", 0)
    top_blocker = blocker_counter.most_common(1)[0] if blocker_counter else ("n/a", 0)

    return {
        "n": n,
        "auth_counter": auth_counter.most_common(),
        "self_serve_counter": self_serve_counter,
        "verdict_counter": verdict_counter,
        "blocker_counter": blocker_counter.most_common(),
        "by_category": by_category,
        "easy_wins": easy_wins,
        "composio_covered_count": len(composio_covered),
        "avg_confidence": avg_confidence,
        "dominant_auth": dominant_auth,
        "top_blocker": top_blocker,
        "self_serve_pct": round(100 * self_serve_counter.get("self_serve", 0) / n) if n else 0,
        "gated_pct": round(100 * self_serve_counter.get("gated", 0) / n) if n else 0,
        "unknown_pct": round(100 * self_serve_counter.get("unknown", 0) / n) if n else 0,
    }


def compute_verification_summary(verification: list[dict] | None) -> dict | None:
    if not verification:
        return None
    fields = ["self_serve", "auth_methods", "buildability_verdict"]
    checked = [v for v in verification if v["human"]["checked"]]
    if not checked:
        return {"checked_count": 0, "total_sample": len(verification), "pass1_acc": None, "pass2_acc": None}
    p1_correct = p1_total = p2_correct = p2_total = 0
    fixes = []   # pass1 wrong -> pass2 right
    regressions = []  # pass1 right -> pass2 wrong
    for v in checked:
        for f in fields:
            j = v["human"]["fields"].get(f)
            if not j:
                continue
            p1_total += 1
            p1_ok = bool(j.get("pass1_correct"))
            p1_correct += 1 if p1_ok else 0
            p2_total += 1
            p2_ok = bool(j.get("pass2_correct"))
            p2_correct += 1 if p2_ok else 0
            if not p1_ok and p2_ok:
                fixes.append({"app": v["name"], "field": f, "note": j.get("note", "")})
            elif p1_ok and not p2_ok:
                regressions.append({"app": v["name"], "field": f, "note": j.get("note", "")})

    return {
        "checked_count": len(checked),
        "total_sample": len(verification),
        "pass1_acc": round(100 * p1_correct / p1_total) if p1_total else None,
        "pass2_acc": round(100 * p2_correct / p2_total) if p2_total else None,
        "p1_correct": p1_correct,
        "p1_total": p1_total,
        "p2_correct": p2_correct,
        "p2_total": p2_total,
        "fixes": fixes,
        "regressions": regressions,
        "sample": verification,
    }


def main() -> None:
    results = load_results()
    verification = load_verification()
    patterns = compute_patterns(results)
    log_counts = parse_run_log()
    verification_summary = compute_verification_summary(verification)

    env = Environment(loader=FileSystemLoader(str(SITE)))
    template = env.get_template("template.html.j2")
    html = template.render(
        results=sorted(results, key=lambda r: r["id"]),
        patterns=patterns,
        log_counts=log_counts,
        verification=verification_summary,
    )
    (SITE / "index.html").write_text(html)
    print(f"Wrote {SITE / 'index.html'} ({len(results)} apps, {len(html):,} bytes)")


if __name__ == "__main__":
    main()
