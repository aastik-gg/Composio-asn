"""The runnable research agent: for each of the 100 apps, check Composio's own
toolkit catalog first, fall back to a Composio-powered Firecrawl search+scrape,
then ask Claude to fill the structured record from that evidence.

Usage:
    python agent/research_agent.py            # run (resumes from checkpoint)
    python agent/research_agent.py --dry-run  # validate apps.json + schema only
    python agent/research_agent.py --limit 5  # only process the first N unresolved apps
"""

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import composio_lookup, composio_tools, prompts  # noqa: E402
from agent.schema import AppRecord, ExtractedFields, LogEntry  # noqa: E402

APPS_PATH = ROOT / "data" / "apps.json"
RESULTS_PATH = ROOT / "data" / "results.json"
LOG_PATH = ROOT / "run_log" / "transcript_notes.md"

MODEL = "claude-sonnet-5"


def log(kind: str, app: dict, detail: str) -> None:
    entry = LogEntry(app_id=app["id"], app_name=app["name"], kind=kind, detail=detail)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(LOG_PATH, "a") as f:
        f.write(f"- `{ts}` **[{entry.kind}]** #{entry.app_id} {entry.app_name} — {entry.detail}\n")


def load_apps() -> list[dict]:
    return json.loads(APPS_PATH.read_text())


def load_results() -> dict[int, dict]:
    if not RESULTS_PATH.exists():
        return {}
    data = json.loads(RESULTS_PATH.read_text())
    return {r["id"]: r for r in data}


def save_results(results: dict[int, dict]) -> None:
    ordered = [results[k] for k in sorted(results.keys())]
    RESULTS_PATH.write_text(json.dumps(ordered, indent=2))


def build_evidence(composio_client, app: dict) -> dict:
    """Always runs both lookups: Composio's toolkit catalog (auth/API-surface
    signal) AND a targeted web search for self-serve/pricing (the catalog
    entry alone doesn't say whether credentials are gated behind a paid plan
    or sales contact — see prompts.py note on this)."""
    hit = composio_lookup.check_toolkit(composio_client, app)
    if hit:
        log("composio_hit", app, f"toolkit slug={hit['slug']}, tools={hit['tools_count']}")

    scraped = composio_tools.search_and_scrape(composio_client, app["name"])
    if scraped["url"]:
        log("web_search_used", app, f"searched self-serve/pricing evidence, top hit {scraped['url']}")
    elif not hit:
        log("hard_failure", app, "Composio search returned nothing and no Composio toolkit exists")

    source = "composio_toolkit" if hit else ("web_search" if scraped["url"] else "unresolved")
    return {
        "source": source,
        "composio": hit,
        "web_url": scraped["url"],
        "web_content": scraped["content"],
        "search_hits": scraped["search_hits"],
    }


def extract(anthropic_client, app: dict, evidence: dict) -> ExtractedFields | None:
    user_prompt = prompts.extraction_user_prompt(app, evidence)
    try:
        resp = anthropic_client.messages.parse(
            model=MODEL,
            max_tokens=1500,
            thinking={"type": "disabled"},
            output_config={"effort": "low"},
            system=prompts.EXTRACTION_SYSTEM,
            messages=[{"role": "user", "content": user_prompt}],
            output_format=ExtractedFields,
        )
    except Exception as e:  # noqa: BLE001
        log("hard_failure", app, f"Anthropic extract() raised: {e}")
        return None
    return resp.parsed_output


def make_record(app: dict, evidence: dict, fields: ExtractedFields | None) -> AppRecord:
    composio_hit = evidence.get("composio")
    slug = composio_hit["slug"] if composio_hit else None
    evidence_url = (composio_hit["docs_url"] if composio_hit else "") or evidence.get("web_url") or ""

    if fields is None:
        return AppRecord(
            id=app["id"],
            name=app["name"],
            category=app["category"],
            hint=app["hint"],
            one_liner="(extraction failed)",
            auth_methods=["Other"],
            self_serve="unknown",
            api_surface="unknown",
            has_existing_mcp=bool(composio_hit),
            composio_toolkit_slug=slug,
            buildability_verdict="blocked",
            blocker="research pipeline failed to extract a record for this app",
            evidence_url=evidence_url,
            confidence=0.0,
            notes="hard failure — see run_log/transcript_notes.md",
            source="unresolved",
        )
    record = AppRecord(
        id=app["id"],
        name=app["name"],
        category=app["category"],
        hint=app["hint"],
        composio_toolkit_slug=slug,
        has_existing_mcp=bool(composio_hit) or fields.has_existing_mcp,
        evidence_url=evidence_url,
        source=evidence["source"],
        **fields.model_dump(exclude={"has_existing_mcp"}),
    )
    if record.confidence < 0.4:
        log("low_confidence", app, f"confidence={record.confidence} verdict={record.buildability_verdict}")
    return record


def run(limit: int | None = None) -> None:
    import anthropic
    from composio import Composio

    composio_client = Composio(api_key=os.environ["COMPOSIO_API_KEY"])
    anthropic_client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    apps = load_apps()
    results = load_results()

    pending = [a for a in apps if a["id"] not in results]
    if limit:
        pending = pending[:limit]

    print(f"{len(results)} already done, {len(pending)} to process this run")

    for i, app in enumerate(pending, 1):
        print(f"[{i}/{len(pending)}] #{app['id']} {app['name']} ({app['category']})")
        try:
            evidence = build_evidence(composio_client, app)
            fields = extract(anthropic_client, app, evidence)
            record = make_record(app, evidence, fields)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            log("hard_failure", app, f"unhandled exception: {e}")
            evidence = {"source": "unresolved", "url": ""}
            record = make_record(app, evidence, None)
        results[app["id"]] = record.model_dump()
        save_results(results)
        time.sleep(0.3)  # light pacing to be gentle on rate limits

    print(f"Done. {len(results)}/{len(apps)} apps in {RESULTS_PATH}")


def dry_run() -> None:
    apps = load_apps()
    assert len(apps) == 100, f"expected 100 apps, got {len(apps)}"
    ids = {a["id"] for a in apps}
    assert len(ids) == 100, "duplicate app ids"
    # schema sanity: build a throwaway record to confirm the model is well-formed
    AppRecord(
        id=1, name="Test", category="Test", hint="test.com",
        one_liner="x", auth_methods=["API key"], self_serve="unknown",
        api_surface="REST", has_existing_mcp=False, buildability_verdict="partial",
        evidence_url="https://example.com", confidence=0.5, source="unresolved",
    )
    print("dry-run OK: 100 apps loaded, schema validates")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    if args.dry_run:
        dry_run()
    else:
        LOG_PATH.parent.mkdir(exist_ok=True)
        if not LOG_PATH.exists():
            LOG_PATH.write_text("# Research agent run log\n\n")
        run(limit=args.limit)
