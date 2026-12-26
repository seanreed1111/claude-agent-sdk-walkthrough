"""Fetches an order from a shop's API and renders the confirmation email."""

from __future__ import annotations

from typing import Any

import requests
from jinja2 import Environment, contextfilter
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

TEMPLATE = """\
<p>Thanks, {{ customer }}!</p>
<ul>
{%- for item in items %}
  <li>{{ item.name }}: {{ item.price | money }}</li>
{%- endfor %}
</ul>
"""


# jinja2 3.1 removed contextfilter (pass_context replaces it), so this module needs
# jinja2 3.0.x until someone changes the code.
@contextfilter
def money(context: Any, amount: float) -> str:
    return f"{context['currency']}{amount:.2f}"


def build_session() -> requests.Session:
    """A session that retries the shop's API when it is briefly unavailable."""
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=0.5, status_forcelist=[502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_order(session: requests.Session, base_url: str, order_id: str) -> dict[str, Any]:
    response = session.get(f"{base_url}/orders/{order_id}", timeout=10)
    response.raise_for_status()
    order: dict[str, Any] = response.json()
    return order


def render_email(order: dict[str, Any]) -> str:
    env = Environment(autoescape=True)
    env.filters["money"] = money
    return env.from_string(TEMPLATE).render(currency="$", **order)
