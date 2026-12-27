from __future__ import annotations

import json

import requests

from order_emails import build_session, fetch_order, render_email

ORDER = {"customer": "Ada <3", "items": [{"name": "Teapot", "price": 24.5}]}


class CannedAdapter(requests.adapters.BaseAdapter):
    """Answers every request from memory, so the tests need no network."""

    def send(self, request, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.url = request.url
        response.request = request
        response._content = json.dumps(ORDER).encode()
        return response

    def close(self) -> None:
        pass


def test_session_retries_when_the_shop_is_unavailable() -> None:
    retry = build_session().get_adapter("https://shop.example").max_retries
    assert retry.total == 3
    assert 503 in retry.status_forcelist


def test_fetch_order_parses_the_response() -> None:
    session = requests.Session()
    session.mount("https://", CannedAdapter())
    assert fetch_order(session, "https://shop.example", "42") == ORDER


def test_email_formats_prices_and_escapes_names() -> None:
    html = render_email(ORDER)
    assert "<li>Teapot: $24.50</li>" in html
    assert "Ada &lt;3" in html
