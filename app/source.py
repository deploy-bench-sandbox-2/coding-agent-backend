import json
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_FAILURES = 5
REQUEST_TIMEOUT_SECONDS = 30


def page_url(source_url, cursor):
    parts = urlsplit(source_url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "cursor"]
    query.append(("cursor", str(cursor)))
    return urlunsplit(parts._replace(query=urlencode(query)))


def fetch_page(source_url, cursor):
    with urllib.request.urlopen(page_url(source_url, cursor), timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return json.load(response)


def page_kind(page):
    if isinstance(page, dict):
        if page.get("pending"):
            return "pending"
        if page.get("done"):
            return "done"
        if "items" in page and "next" in page:
            return "batch"
    raise ValueError(f"unexpected page from source: {str(page)[:200]}")
