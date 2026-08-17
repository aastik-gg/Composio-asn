"""The agent's search/fetch "hands" — routed through Composio's own hosted
`composio_search` toolkit via the real Composio SDK (client.tools.execute),
not a bespoke scraper. COMPOSIO_SEARCH_WEB and COMPOSIO_SEARCH_FETCH_URL_CONTENT
are both `no_auth` tools (confirmed via client.tools.retrieve) — no connected
account or third-party API key needed, just the COMPOSIO_API_KEY itself.

(An earlier version of this module routed through Composio's Firecrawl toolkit,
but Firecrawl needs a connected account with the user's own Firecrawl key —
composio_search is the no-friction, no-extra-signup path and is itself a
Composio-native toolkit, so it's still literally "the agent's hands are
Composio tool calls".)
"""

import composio_client

SEARCH_SLUG = "COMPOSIO_SEARCH_WEB"
FETCH_SLUG = "COMPOSIO_SEARCH_FETCH_URL_CONTENT"


def search_web(client, query: str) -> dict:
    """Returns {"answer": str, "citations": [{"url":..., "title":...}, ...]}"""
    try:
        result = client.tools.execute(
            slug=SEARCH_SLUG,
            arguments={"query": query},
            dangerously_skip_version_check=True,
        )
    except composio_client.APIStatusError:
        return {"answer": "", "citations": []}
    data = result.data if hasattr(result, "data") else result
    if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
        data = data["data"]  # SDK wraps the tool's own payload under an extra "data" key
    if not isinstance(data, dict):
        return {"answer": "", "citations": []}
    return {"answer": data.get("answer", ""), "citations": data.get("citations", []) or []}


def fetch_url_content(client, url: str) -> str:
    try:
        result = client.tools.execute(
            slug=FETCH_SLUG,
            arguments={"urls": [url], "text": True},
            dangerously_skip_version_check=True,
        )
    except composio_client.APIStatusError:
        return ""
    data = result.data if hasattr(result, "data") else result
    if isinstance(data, dict) and "data" in data and isinstance(data["data"], dict):
        data = data["data"]
    if not isinstance(data, dict):
        return ""
    results = data.get("results") or []
    if not results:
        return ""
    return str(results[0].get("text", ""))[:15000]


def search_and_scrape(client, app_name: str) -> dict:
    """Find the app's developer docs and read them. Returns evidence dict.

    Uses the synthesized `answer` from COMPOSIO_SEARCH_WEB as the primary
    evidence (it already reasons over multiple sources with citations), plus
    the raw fetched text of the top-cited URL for a grounding quote.
    """
    query = f"{app_name} API documentation authentication self-serve developer access"
    search = search_web(client, query)
    citations = search["citations"]
    top_url = citations[0]["url"] if citations else ""
    fetched = fetch_url_content(client, top_url) if top_url else ""
    content_parts = []
    if search["answer"]:
        content_parts.append("SYNTHESIZED SEARCH ANSWER:\n" + search["answer"])
    if fetched:
        content_parts.append(f"\nRAW PAGE TEXT ({top_url}):\n" + fetched)
    return {
        "url": top_url,
        "content": "\n".join(content_parts),
        "search_hits": citations[:5],
    }
