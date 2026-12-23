"""Zero-API-key RSS and GDELT live news connector (flagged off during structured evaluation).

Optional NEWSAPI_KEY and TAVILY_API_KEY hooks are supported when configured in .env.
All ingested items normalize strictly into the external_signals PostgreSQL schema
with is_live_ingested = TRUE.
"""

from __future__ import annotations

import hashlib
import os
import xml.etree.ElementTree as ET
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import psycopg

from backend.app.analytics.db import fetch_all

GDELT_DOC_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"


def is_live_signals_enabled() -> bool:
    return os.getenv("ENABLE_LIVE_SIGNALS", "false").strip().lower() in ("1", "true", "yes")


def _make_live_signal_id(source_url: str) -> str:
    digest = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:10].upper()
    return f"SIG-LIVE-{digest}"


def _parse_pub_date(raw: str | None) -> str:
    if not raw:
        return date.today().isoformat()
    raw = raw.strip()
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except Exception:
        pass
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        return date.today().isoformat()


def _infer_region(text: str) -> str:
    low = text.lower()
    if "bahrain" in low or "manama" in low:
        return "BH"
    if "saudi" in low or "riyadh" in low or "jeddah" in low:
        return "SA"
    if "uae" in low or "dubai" in low or "abu dhabi" in low or "emirates" in low:
        return "AE"
    if "gcc" in low or "gulf" in low or "mena" in low:
        return "GCC"
    return "GLOBAL"


def _infer_signal_type(text: str, competitor_id: str | None) -> str:
    low = text.lower()
    if any(k in low for k in ("price", "pricing", "discount", "bundle", "tariff")):
        return "pricing_change"
    if any(k in low for k in ("launch", "release", "feature", "product")):
        return "feature_launch"
    if any(k in low for k in ("interest rate", "central bank", "fed", "cbuae", "sama", "cbb")):
        return "interest_rate"
    if any(k in low for k in ("regulation", "compliance", "e-invoicing", "law")):
        return "regulatory"
    if competitor_id:
        return "promo_campaign"
    return "macro_demand"


def parse_rss_xml(
    xml_text: str,
    *,
    source_name: str,
    competitor_id: str | None = None,
    default_scope: str = "global_macro",
    max_items: int = 10,
) -> list[dict[str, Any]]:
    """Parse standard RSS 2.0 XML into normalized external_signals dicts."""
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for node in root.findall(".//item")[:max_items]:
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        desc = (node.findtext("description") or "").strip()
        pub = _parse_pub_date(node.findtext("pubDate"))
        if not title or not link:
            continue
        combined = f"{title} {desc}"
        region = _infer_region(combined)
        scope = "competitor_move" if competitor_id else ("local_gcc_macro" if region in ("BH", "SA", "AE", "GCC") else default_scope)
        items.append(
            {
                "signal_id": _make_live_signal_id(link),
                "published_date": pub,
                "signal_scope": scope,
                "signal_type": _infer_signal_type(combined, competitor_id),
                "region": region,
                "segment": "ALL",
                "competitor_id": competitor_id,
                "title": title[:240],
                "summary": (desc or title)[:600],
                "source_name": source_name,
                "source_url": link,
                "is_live_ingested": True,
            }
        )
    return items


def parse_gdelt_json(
    payload: dict[str, Any],
    *,
    competitor_id: str | None = None,
    max_items: int = 10,
) -> list[dict[str, Any]]:
    """Parse GDELT 2.0 Doc API JSON article list into normalized external_signals dicts."""
    articles = payload.get("articles") or []
    items: list[dict[str, Any]] = []
    for art in articles[:max_items]:
        title = str(art.get("title") or "").strip()
        url = str(art.get("url") or "").strip()
        if not title or not url:
            continue
        pub = _parse_pub_date(art.get("seendate"))
        domain = str(art.get("domain") or "GDELT News")
        region = _infer_region(title)
        scope = "competitor_move" if competitor_id else ("local_gcc_macro" if region in ("BH", "SA", "AE", "GCC") else "global_macro")
        items.append(
            {
                "signal_id": _make_live_signal_id(url),
                "published_date": pub,
                "signal_scope": scope,
                "signal_type": _infer_signal_type(title, competitor_id),
                "region": region,
                "segment": "ALL",
                "competitor_id": competitor_id,
                "title": title[:240],
                "summary": f"Live news match from {domain}: {title}"[:600],
                "source_name": domain,
                "source_url": url,
                "is_live_ingested": True,
            }
        )
    return items


def _fetch_gdelt(client: httpx.Client, query: str, competitor_id: str | None, max_items: int) -> list[dict[str, Any]]:
    params = {"query": query, "mode": "artlist", "format": "json", "maxrecords": max_items}
    resp = client.get(GDELT_DOC_ENDPOINT, params=params)
    resp.raise_for_status()
    return parse_gdelt_json(resp.json(), competitor_id=competitor_id, max_items=max_items)


def _fetch_optional_newsapi(client: httpx.Client, query: str, competitor_id: str | None, max_items: int) -> list[dict[str, Any]]:
    api_key = os.getenv("NEWSAPI_KEY", "").strip()
    if not api_key:
        return []
    resp = client.get(
        "https://newsapi.org/v2/everything",
        params={"q": query, "pageSize": max_items, "sortBy": "publishedAt", "apiKey": api_key},
    )
    resp.raise_for_status()
    out: list[dict[str, Any]] = []
    for art in (resp.json().get("articles") or [])[:max_items]:
        title = str(art.get("title") or "").strip()
        url = str(art.get("url") or "").strip()
        desc = str(art.get("description") or title).strip()
        if not title or not url:
            continue
        combined = f"{title} {desc}"
        region = _infer_region(combined)
        out.append(
            {
                "signal_id": _make_live_signal_id(url),
                "published_date": _parse_pub_date(art.get("publishedAt")),
                "signal_scope": "competitor_move" if competitor_id else ("local_gcc_macro" if region in ("BH", "SA", "AE", "GCC") else "global_macro"),
                "signal_type": _infer_signal_type(combined, competitor_id),
                "region": region,
                "segment": "ALL",
                "competitor_id": competitor_id,
                "title": title[:240],
                "summary": desc[:600],
                "source_name": str((art.get("source") or {}).get("name") or "NewsAPI"),
                "source_url": url,
                "is_live_ingested": True,
            }
        )
    return out


def sync_live_signals_for_scenario(
    conn: psycopg.Connection,
    scenario_id: str,
    *,
    rss_urls: list[str] | None = None,
    max_items: int = 10,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Fetch GCC/global macro and watched-competitor news into external_signals (deduplicated)."""
    if not is_live_signals_enabled():
        raise PermissionError("Live signal ingestion is disabled (set ENABLE_LIVE_SIGNALS=true).")

    watched = fetch_all(
        conn,
        "SELECT competitor_id, name FROM competitors WHERE scenario_id = %s AND is_watched = TRUE ORDER BY competitor_id",
        (scenario_id,),
    )
    existing_urls = {
        r["source_url"]
        for r in fetch_all(conn, "SELECT source_url FROM external_signals WHERE scenario_id = %s", (scenario_id,))
    }

    candidates: list[dict[str, Any]] = []
    client = http_client or httpx.Client(timeout=15.0)
    should_close = http_client is None
    try:
        candidates.extend(_fetch_gdelt(client, '(Bahrain OR "Saudi Arabia" OR UAE) (SaaS OR enterprise OR procurement)', None, max_items))
        for comp in watched:
            candidates.extend(_fetch_gdelt(client, f'"{comp["name"]}"', comp["competitor_id"], max(2, max_items // 2)))
            candidates.extend(_fetch_optional_newsapi(client, comp["name"], comp["competitor_id"], max(2, max_items // 2)))
        for url in rss_urls or []:
            r = client.get(url)
            r.raise_for_status()
            candidates.extend(parse_rss_xml(r.text, source_name=url, max_items=max_items))
    finally:
        if should_close:
            client.close()

    inserted = 0
    with conn.transaction():
        with conn.cursor() as cur:
            for item in candidates:
                if item["source_url"] in existing_urls:
                    continue
                cur.execute(
                    """
                    INSERT INTO external_signals (
                        scenario_id, signal_id, published_date, signal_scope, signal_type,
                        region, segment, competitor_id, title, summary,
                        source_name, source_url, is_live_ingested
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s
                    )
                    ON CONFLICT (scenario_id, signal_id) DO NOTHING
                    """,
                    (
                        scenario_id,
                        item["signal_id"],
                        item["published_date"],
                        item["signal_scope"],
                        item["signal_type"],
                        item["region"],
                        item["segment"],
                        item["competitor_id"],
                        item["title"],
                        item["summary"],
                        item["source_name"],
                        item["source_url"],
                        True,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
                    existing_urls.add(item["source_url"])

    return {"scenario_id": scenario_id, "fetched_candidates": len(candidates), "inserted": inserted}
