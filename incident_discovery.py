"""Discover recent reports from a fixed, curated public source."""

import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

import extract

FEED = "https://misaligned.fyi/updates/feed.xml"
PUBLISHER = "misaligned.fyi"
NS = {"a": "http://www.w3.org/2005/Atom"}
MAX_CASES = 8
MAX_COVERAGE_PER_CASE = 12


def source_link(value):
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.netloc == PUBLISHER and len(value) <= 2048
                and not any(char.isspace() for char in value)):
            return url
    except ValueError:
        pass
    return None


def case_url(value):
    url = source_link(value)
    if url and re.fullmatch(r"/cases/[a-z0-9-]+/?", url.path):
        return f"https://{PUBLISHER}{url.path.rstrip('/')}"
    return None


def parse_feed(data):
    # Atom is text. Reject document type declarations before parsing upstream input.
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("The incident feed contains unsupported declarations.")
    root = ET.fromstring(text)
    if root.tag != f"{{{NS['a']}}}feed":
        raise ValueError("The incident source did not return an Atom feed.")
    cases = {}
    for entry in root.findall("a:entry", NS):
        source_id = (entry.findtext("a:id", "", NS)).strip()[:500]
        title = " ".join(entry.findtext("a:title", "", NS).split())[:160]
        excerpt = " ".join(entry.findtext("a:summary", "", NS).split())[:1700]
        if not source_id or not title or not excerpt:
            continue
        links = [(link.get("rel", "alternate"), url) for link in entry.findall("a:link", NS)
                 if (url := source_link(link.get("href", ""))) is not None]
        alternate = next((url for rel, url in links if rel == "alternate"), None)
        linked_cases = dict.fromkeys(
            case for rel, url in links
            if rel in {"alternate", "related"} and (case := case_url(url.geturl()))
        )
        direct_case = case_url(alternate.geturl()) if alternate else None
        # A direct case account remains specific to its own case even if it links to others.
        primary_case = direct_case or (next(iter(linked_cases)) if len(linked_cases) == 1 else None)
        for case in linked_cases:
            coverage = cases.setdefault(case, {})
            coverage.setdefault(source_id, {
                "key": source_id, "title": title, "excerpt": excerpt,
                "url": alternate.geturl() if alternate else case,
                "published_at": (entry.findtext("a:published", "", NS) or
                                 entry.findtext("a:updated", "", NS)).strip()[:50],
                "case_specific": case == primary_case,
            })
    return {
        url: sorted(coverage.values(), key=lambda source: source["case_specific"], reverse=True)[:MAX_COVERAGE_PER_CASE]
        for url, coverage in list(cases.items())[:MAX_CASES]
    }


def fetch():
    _, data = extract.fetch(FEED, content_types=("application/atom+xml", "application/xml", "text/xml"))
    try:
        return parse_feed(data)
    except (ET.ParseError, UnicodeError) as error:
        raise ValueError("The incident source returned unreadable Atom data.") from error
