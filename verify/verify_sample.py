"""Verification loop: build a pass-2 (critic/grounding) re-check for a stratified
sample, so we can score pass-1 vs pass-2 accuracy against a human cross-check of
the real docs. This script produces the machine side (pass 1 + pass 2 records);
the human cross-check (data/verification.json's "human" field) is filled in
separately by manually reading each sampled app's real evidence_url.

Usage:
    python verify/verify_sample.py            # build sample + pass1/pass2 -> data/verification.json
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import composio_lookup, composio_tools, prompts  # noqa: E402
from agent.schema import ExtractedFields  # noqa: E402
from agent.research_agent import make_record, MODEL  # noqa: E402

RESULTS_PATH = ROOT / "data" / "results.json"
APPS_PATH = ROOT / "data" / "apps.json"
VERIFICATION_PATH = ROOT / "data" / "verification.json"

SAMPLE_PER_CATEGORY = 1
LOW_CONFIDENCE_EXTRA = 5


def select_sample(apps: list[dict], results: list[dict]) -> list[dict]:
    by_id = {r["id"]: r for r in results}
    by_category: dict[str, list[dict]] = {}
    for app in apps:
        by_category.setdefault(app["category"], []).append(app)

    sample_ids: set[int] = set()
    for category, category_apps in by_category.items():
        # prefer a composio_toolkit-sourced app first (so pass2 can also probe
        # the "composio catalog + no web self-serve grounding" failure mode)
        candidates = sorted(category_apps, key=lambda a: by_id.get(a["id"], {}).get("confidence", 1))
        for a in candidates[:SAMPLE_PER_CATEGORY]:
            sample_ids.add(a["id"])

    low_conf = sorted(results, key=lambda r: r["confidence"])[:LOW_CONFIDENCE_EXTRA]
    for r in low_conf:
        sample_ids.add(r["id"])

    return [a for a in apps if a["id"] in sample_ids]


def critic_pass(anthropic_client, composio_client, app: dict, prior_record: dict) -> dict:
    # Re-fetch evidence fresh (docs don't change in this short window; this also
    # naturally re-exercises the full pipeline, not a cached copy).
    hit = composio_lookup.check_toolkit(composio_client, app)
    scraped = composio_tools.search_and_scrape(composio_client, app["name"])
    evidence = {
        "source": "composio_toolkit" if hit else ("web_search" if scraped["url"] else "unresolved"),
        "composio": hit,
        "web_url": scraped["url"],
        "web_content": scraped["content"],
    }

    user_prompt = prompts.critic_user_prompt(app, evidence, prior_record)
    resp = anthropic_client.messages.parse(
        model=MODEL,
        max_tokens=1500,
        thinking={"type": "disabled"},
        output_config={"effort": "low"},
        system=prompts.CRITIC_SYSTEM,
        messages=[{"role": "user", "content": user_prompt}],
        output_format=ExtractedFields,
    )
    fields = resp.parsed_output
    record = make_record(app, evidence, fields)
    return record.model_dump()


def main() -> None:
    load_dotenv(ROOT / ".env")
    import anthropic
    from composio import Composio

    composio_client = Composio(api_key=os.environ["COMPOSIO_API_KEY"])
    anthropic_client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    apps = json.loads(APPS_PATH.read_text())
    results = json.loads(RESULTS_PATH.read_text())
    sample_apps = select_sample(apps, results)
    by_id = {r["id"]: r for r in results}

    print(f"Sample: {len(sample_apps)} apps across categories + low-confidence")

    entries = []
    for i, app in enumerate(sample_apps, 1):
        pass1 = by_id[app["id"]]
        print(f"[{i}/{len(sample_apps)}] critic pass on #{app['id']} {app['name']}")
        pass2 = critic_pass(anthropic_client, composio_client, app, pass1)
        entries.append({
            "app_id": app["id"],
            "name": app["name"],
            "category": app["category"],
            "pass1": pass1,
            "pass2": pass2,
            "human": {
                "checked": False,
                "fields": {},  # filled in manually: {"self_serve": {"pass1_correct": bool, "pass2_correct": bool, "note": str}, ...}
            },
        })
        VERIFICATION_PATH.write_text(json.dumps(entries, indent=2))

    print(f"Wrote {len(entries)} sample entries to {VERIFICATION_PATH}")


if __name__ == "__main__":
    main()
