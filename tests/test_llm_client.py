"""Unit tests for the universal any-provider LLM adapter and live RSS/GDELT signal parsers."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from backend.app.ai.llm_client import LLMConfig, UniversalLLMClient
from backend.app.connectors.live_signals import parse_gdelt_json, parse_rss_xml


class _DemoOutput(BaseModel):
    verdict: str
    score: int


def test_openai_compatible_adapter_with_markdown_fence_and_retry() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.path.endswith("/chat/completions")
        body = json.loads(request.content.decode("utf-8"))
        assert body["temperature"] == 0.0
        if calls["n"] == 1:
            content = '{"verdict": "missing_score"}'
        else:
            content = '```json\n{"verdict": "ok", "score": 99}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    cfg = LLMConfig(provider="openai_compatible", base_url="https://mock.local/v1", api_key="sk-test", model="test-model")
    client = UniversalLLMClient(cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = client.complete_structured("sys", "user", _DemoOutput)
    assert out == _DemoOutput(verdict="ok", score=99)
    assert calls["n"] == 2


def test_ollama_native_adapter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/api/chat")
        body = json.loads(request.content.decode("utf-8"))
        assert body["format"] == "json"
        assert body["stream"] is False
        return httpx.Response(200, json={"message": {"content": '{"verdict": "local", "score": 7}'}})

    cfg = LLMConfig(provider="ollama", base_url="http://localhost:11434", model="qwen2.5:14b")
    client = UniversalLLMClient(cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.complete_structured("sys", "user", _DemoOutput) == _DemoOutput(verdict="local", score=7)


def test_gemini_adapter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(request.url)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"verdict": "gem", "score": 11}'}]}}]},
        )

    cfg = LLMConfig(provider="gemini", api_key="gem-test", model="gemini-2.5-flash")
    client = UniversalLLMClient(cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.complete_structured("sys", "user", _DemoOutput) == _DemoOutput(verdict="gem", score=11)


def test_anthropic_adapter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/v1/messages")
        assert request.headers["x-api-key"] == "ant-test"
        return httpx.Response(200, json={"content": [{"text": '{"verdict": "claude", "score": 42}'}]})

    cfg = LLMConfig(provider="anthropic", api_key="ant-test", model="claude-sonnet-4-20250514")
    client = UniversalLLMClient(cfg, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.complete_structured("sys", "user", _DemoOutput) == _DemoOutput(verdict="claude", score=42)


def test_parse_rss_xml_normalizes_external_signals() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>GCC Wire</title>
      <item>
        <title>AlphaField cuts SaaS pricing across Saudi Arabia</title>
        <link>https://news.example.com/sa-pricing</link>
        <description>Competitive pricing bundle launched in Riyadh.</description>
        <pubDate>Wed, 01 Apr 2026 09:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    items = parse_rss_xml(xml, source_name="GCC Wire", competitor_id="COMP-ALPHA")
    assert len(items) == 1
    assert items[0]["signal_id"].startswith("SIG-LIVE-")
    assert items[0]["region"] == "SA"
    assert items[0]["signal_scope"] == "competitor_move"
    assert items[0]["signal_type"] == "pricing_change"
    assert items[0]["is_live_ingested"] is True
    assert items[0]["published_date"] == "2026-04-01"


def test_parse_gdelt_json_normalizes_external_signals() -> None:
    payload = {
        "articles": [
            {
                "title": "Central Bank in Bahrain holds benchmark interest rate steady",
                "url": "https://gdelt.example.com/bh-rates",
                "seendate": "20260405T120000Z",
                "domain": "example.com",
            }
        ]
    }
    items = parse_gdelt_json(payload)
    assert len(items) == 1
    assert items[0]["region"] == "BH"
    assert items[0]["signal_scope"] == "local_gcc_macro"
    assert items[0]["signal_type"] == "interest_rate"
    assert items[0]["published_date"] == "2026-04-05"
