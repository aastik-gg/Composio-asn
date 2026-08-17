# Composio App Ops — 100-app research agent

Research pipeline + case-study page for the AI Product Ops Intern take-home. For
each of 100 apps across 10 categories, an agent (Claude, reasoning; Composio SDK,
tools) researches auth method, self-serve vs gated, API surface, existing MCP/
Composio toolkit, and a buildability verdict — with evidence and a self-reported
confidence per record. See `site/index.html` for the findings, patterns, and
verification write-up.

## What's real here

- `agent/research_agent.py` is not a demo script — it's the literal thing that
  produced `data/results.json`. Re-run it and you reproduce the dataset.
- Composio is used as the **tool layer**, not the agent: `agent/composio_lookup.py`
  checks Composio's own toolkit catalog (`client.toolkits.get`, no key needed) for
  each app, and `agent/composio_tools.py` calls Composio's no-auth `composio_search`
  toolkit (`COMPOSIO_SEARCH_WEB` / `COMPOSIO_SEARCH_FETCH_URL_CONTENT`) as the
  agent's search/fetch tool. The agent — the thing that decides what to search,
  judges the evidence, and fills the record — is Claude, called via the real
  Anthropic API (`client.messages.parse`, structured outputs).
- `verify/verify_sample.py` re-runs a critic/grounding pass on a stratified
  sample and produces the pass-1 vs pass-2 comparison shown on the site.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env` with your own keys (never commit it — it's gitignored):

- `COMPOSIO_API_KEY` — free at [app.composio.dev](https://app.composio.dev)
- `ANTHROPIC_API_KEY` — from the [Anthropic Console](https://console.anthropic.com)

Both are cheap to run: the full 100-app pass costs roughly **$1–3** in Anthropic
API usage (Claude Sonnet 5, low effort, thinking disabled — this is structured
extraction, not deep reasoning) plus Composio's own free tier for the tool calls.

## Run it

```bash
# 1. Research all 100 apps (resumable — re-running skips apps already in results.json)
python agent/research_agent.py

# Sanity-check without hitting any API:
python agent/research_agent.py --dry-run

# Process just the next N unresolved apps (useful for testing):
python agent/research_agent.py --limit 5

# 2. Build the verification sample (stratified across categories + low-confidence
#    apps) and run the pass-2 critic/grounding re-check:
python verify/verify_sample.py

# 3. Regenerate the case-study page:
python site/build_site.py
```

`data/results.json` is checkpointed after every app, so a crash or rate-limit
mid-run loses nothing — just re-run the same command.

## How the pipeline works

For each app:

1. **`composio_lookup.check_toolkit`** — does Composio already ship a toolkit for
   this app? If yes, this is treated as strong evidence for auth method and
   "existing MCP" (auth scheme and tool/trigger counts come straight from
   Composio's own catalog metadata).
2. **`composio_tools.search_and_scrape`** — always run, even when a Composio
   toolkit exists, because the catalog entry tells you the API/auth mechanism
   exists, not whether getting credentials is self-serve or gated behind a paid
   plan or sales contact. Uses Composio's `composio_search` toolkit
   (`COMPOSIO_SEARCH_WEB` for a synthesized, cited answer;
   `COMPOSIO_SEARCH_FETCH_URL_CONTENT` to pull the raw text of the top citation)
   — both `no_auth` tools, so no third-party API key or connected account needed.
3. **`extract()`** — Claude (`claude-sonnet-5`, structured outputs via
   `output_config.format`/`output_format=ExtractedFields`) fills the record from
   *only* the evidence gathered above, with a required evidence quote and a
   self-reported confidence. The system prompt explicitly forbids answering from
   general/training knowledge — see the note below on why that rule matters.

### A real bug the process caught

During a 4-app test run before the full 100-app pass, the self-serve field was
being answered confidently even for apps where the only evidence was Composio's
toolkit catalog entry (which doesn't cover pricing/gating at all) — the model was
filling the gap from outside knowledge, violating its own instructions. Fixed by
always running the self-serve/pricing web search regardless of whether a Composio
toolkit exists (see `build_evidence()` in `agent/research_agent.py`), then
re-tested before running the full batch. This is exactly the kind of thing the
verification loop is designed to catch systematically — see `site/index.html` §
Verification for the sampled pass-1/pass-2 accuracy numbers.

## Repo layout

```
data/apps.json           the 100 apps (from the assignment), structured
data/results.json        the agent's output — one record per app
data/verification.json   stratified sample: pass-1 vs pass-2 + human cross-check
agent/                   the research pipeline
verify/verify_sample.py  verification loop (critic pass + sample selection)
site/                    build_site.py + template.html.j2 -> index.html (the deliverable)
run_log/transcript_notes.md   what happened during the real run — composio hits,
                               web-search fallbacks, low-confidence flags, hard failures
```

## What's honestly unresolved

All 100 apps produced a record (no `source: "unresolved"` entries in this run —
the `COMPOSIO_SEARCH_WEB` + Composio-catalog combination found *some* evidence
for every app), but "produced a record" isn't the same as "got it right." Several
apps genuinely defeated the search — most visibly two name collisions the agent
caught and flagged itself rather than confidently guessing:

- **Sherlock** (the OSINT username-search CLI, `github.com/sherlock-project/sherlock`)
  — search kept returning an unrelated "Sherlock" email-verification API. Landed
  at `confidence: 0.15`, verdict `blocked`, with `notes` explicitly stating the
  evidence mismatch.
- **Mermaid CLI** — first pass returned an unrelated coral-reef-monitoring
  "MERMAID" API (`confidence: 0.2`); the verification pass's fresh search found
  the real `github.com/mermaid-js/mermaid-cli` project and correctly re-graded it
  (`confidence: 0.7`).

See `site/index.html` § Verification for the full pass-1-vs-pass-2 hits/misses
table, including where the critic re-check pass *introduced* a new mistake
(Front) alongside fixing a real one (Meta Ads) — reported honestly as a flat net
accuracy on the sample, not a manufactured improvement number.
