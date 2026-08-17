"""Check whether Composio already ships a toolkit for an app.

Uses the real Composio SDK (`client.toolkits.get`) rather than screen-scraping
docs.composio.dev, since the SDK returns structured auth-scheme and tool-count
data straight from Composio's own catalog. docs.composio.dev/toolkits/<slug>
is still used as the human-readable evidence URL in the output record.
"""

import re

import composio_client

CANDIDATE_SUFFIXES = ["", "_crm", "_ads", "_commerce"]


def _slug_candidates(name: str) -> list[str]:
    base = name.lower()
    base = re.sub(r"\([^)]*\)", "", base)  # drop parenthetical hints
    base = base.strip()
    variants = set()
    stripped = re.sub(r"[^a-z0-9\s\-]", "", base).strip()
    no_space = re.sub(r"\s+", "", stripped)
    underscored = re.sub(r"\s+", "_", stripped)
    dashed = re.sub(r"\s+", "-", stripped)
    for v in (no_space, underscored, dashed):
        if v:
            variants.add(v)
    # common shorthand: "Google Ads" -> "googleads", "Meta Ads" -> "facebook_ads" style guesses
    first_word = stripped.split(" ")[0] if " " in stripped else stripped
    if first_word:
        variants.add(first_word)
    return list(variants)


def check_toolkit(client, app: dict) -> dict | None:
    """Return {"slug", "auth_modes", "tools_count", "description", "docs_url"} or None."""
    for slug in _slug_candidates(app["name"]):
        try:
            resp = client.toolkits.get(slug=slug)
        except (composio_client.NotFoundError, composio_client.BadRequestError):
            continue
        except composio_client.APIStatusError:
            continue
        if resp is None:
            continue
        auth_modes = sorted({d.mode for d in (resp.auth_config_details or []) if d and d.mode})
        return {
            "slug": resp.slug,
            "auth_modes": auth_modes,
            "tools_count": resp.meta.tools_count if resp.meta else None,
            "triggers_count": resp.meta.triggers_count if resp.meta else None,
            "description": resp.meta.description if resp.meta else "",
            "docs_url": f"https://docs.composio.dev/toolkits/{resp.slug}",
        }
    return None
