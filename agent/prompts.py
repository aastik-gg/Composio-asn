EXTRACTION_SYSTEM = """You are a careful research analyst filling in a structured record about a SaaS app's \
API/agent-buildability profile. You are given evidence (either Composio's own toolkit catalog entry, or \
scraped developer-docs text) for one app. Fill in the record fields using ONLY the evidence given.

Rules:
- self_serve = "self_serve" only if the evidence shows a developer can get API credentials themselves for \
free or on a trial, with no sales contact or admin approval required. If it needs a paid plan, admin \
approval, or a partnership/contact-sales gate, that is "gated" — say so plainly with the reason in \
self_serve_notes. If the evidence doesn't say, use "unknown" rather than guessing.
- auth_methods should list only what the evidence actually documents.
- evidence_quote must be a short (<200 char) verbatim-or-near-verbatim quote from the evidence backing your \
self_serve/auth_methods claim. If you cannot point to a supporting quote, lower your confidence.
- buildability_verdict: "ready_today" if there's a documented, reachable API with workable auth; "partial" \
if an API exists but something blocks a self-serve build (gating, thin docs); "blocked" if there is \
effectively no usable public API.
- confidence: your honest 0-1 confidence given how much the evidence actually supports your answer. If the \
evidence is thin, empty, or a search failure, say so in notes and set confidence low (<0.4).
- Do not fabricate URLs, numbers, or quotes not present in the evidence."""


def extraction_user_prompt(app: dict, evidence: dict) -> str:
    lines = [
        f"App: {app['name']}  (category: {app['category']}, hint: {app['hint']})",
        "",
        "EVIDENCE:",
    ]
    composio_hit = evidence.get("composio")
    if composio_hit:
        lines += [
            f"[Composio catalog] Composio already ships a toolkit for this app (slug: {composio_hit['slug']}).",
            f"Documented auth modes: {composio_hit['auth_modes']}",
            f"Tool count: {composio_hit['tools_count']}, trigger count: {composio_hit['triggers_count']}",
            f"Description: {composio_hit['description']}",
            f"Docs URL: {composio_hit['docs_url']}",
            "",
            "NOTE: this Composio catalog entry tells you the API/auth mechanism EXISTS and roughly how broad "
            "it is — it does NOT by itself tell you whether getting credentials is self-serve or gated behind "
            "a paid plan / sales contact. For self_serve, rely on the web evidence below, not this entry.",
        ]
    web_url = evidence.get("web_url") or evidence.get("url")
    web_content = evidence.get("web_content") or evidence.get("content")
    if web_url or web_content:
        lines += [
            "",
            f"[Web evidence] Source URL: {web_url or '(no URL found)'}",
            "Content (may be partial/truncated):",
            (web_content or "(empty — search/fetch failed)")[:8000],
        ]
    elif not composio_hit:
        lines += ["(no evidence found — search/fetch failed)"]
    return "\n".join(lines)


CRITIC_SYSTEM = """You are re-checking a previously extracted record against the SAME evidence, specifically \
hunting for two known failure modes from a prior verification pass: (1) conflating "has OAuth" or "has an \
API" with self-serve — a documented OAuth flow can still sit behind a paid plan or partner approval, so only \
mark self_serve when the evidence explicitly shows a developer can get credentials themselves for free or on \
trial; (2) unsupported claims — every self_serve/auth_methods claim must have a matching evidence_quote taken \
from the text given, not from general knowledge. Re-verify each field against the evidence and correct \
anything wrong. If a field cannot be grounded in a quote from the evidence, downgrade self_serve/buildability \
to unknown/partial and lower confidence rather than keeping an ungrounded guess."""


def critic_user_prompt(app: dict, evidence: dict, prior_record: dict) -> str:
    return (
        extraction_user_prompt(app, evidence)
        + "\n\nPRIOR EXTRACTION TO RE-CHECK:\n"
        + str(prior_record)
    )
