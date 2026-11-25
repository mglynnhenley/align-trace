"""Extract cited passages from one public page without executing its content."""

import http.client
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

import routing

MAX_BYTES = 2_000_000
MAX_FINDINGS = 8
HTML_TYPES = ("text/html", "application/xhtml+xml")
ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?"
ARTICLE_BODY = re.compile(r"results?|findings|observations?|case stud|evaluation|experiments?|discussion", re.I)
RESULTS = re.compile(r"results?|findings|observations?|case stud", re.I)
ACTOR = re.compile(r"\b(?:agents?|models?|assistants?|systems?|llms?)\b", re.I)
OUTCOME = re.compile(
    r"\b(?:observed|demonstrat\w+|exhibit\w+|refus\w+|attempt\w+|misalign\w+|"
    r"fail\w+|succeed\w+|rates?|measur\w+|found|reported|performed|outperform\w+)\b", re.I
)
SKIP = re.compile(r"^(?:[\d.]+\s*)?(?:references|bibliography|acknowledg\w*|author contributions)\b", re.I)


def normalize_url(value):
    try:
        parts = urlsplit(value.strip())
        host = (parts.hostname or "").encode("idna").decode().lower().rstrip(".")
        port = parts.port
    except (ValueError, UnicodeError) as error:
        raise ValueError("Enter a valid public HTTP or HTTPS link.") from error
    default_port = {"https": 443, "http": 80}.get(parts.scheme)
    if (not default_port or port not in (None, default_port) or parts.username is not None
            or parts.password is not None or not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]+", host)):
        raise ValueError("Enter a public HTTP or HTTPS link on its standard port.")
    path = parts.path or "/"
    if host in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        match = re.fullmatch(rf"/(?:abs|pdf|html)/({ARXIV_ID})(?:\.pdf)?/?", path)
        if match:
            return f"https://arxiv.org/html/{match[1]}"
    query = urlencode([(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
                       if not key.lower().startswith("utm_")])
    return urlunsplit((parts.scheme, host, quote(path, safe="/%:@!$&'()*+,;=-._~"), query, ""))


def public_address(host, port):
    addresses = {item[4][0] for item in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)}
    if not addresses:
        raise ValueError("The website address could not be resolved.")
    for value in addresses:
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError("The link must resolve to a public address.")
    return sorted(addresses)[0]


class ArticleConnection(http.client.HTTPConnection):
    def __init__(self, host, port, address, secure, timeout):
        super().__init__(host, port, timeout=timeout)
        self.address = address
        self.secure = secure

    def connect(self):
        socket_connection = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = (ssl.create_default_context().wrap_socket(socket_connection, server_hostname=self.host)
                         if self.secure else socket_connection)
        except BaseException:
            socket_connection.close()
            raise


def fetch(url, *, content_types=HTML_TYPES):
    deadline = time.monotonic() + 12
    for _ in range(5):
        parts = urlsplit(url)
        secure = parts.scheme == "https"
        port = 443 if secure else 80
        address = public_address(parts.hostname, port)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        conn = ArticleConnection(parts.hostname, port, address, secure, min(5, remaining))
        try:
            target = parts.path + ("?" + parts.query if parts.query else "")
            conn.request("GET", target, headers={
                "User-Agent": "AlignTrace source reader/1.0", "Accept": ",".join(content_types),
                "Accept-Encoding": "identity", "Connection": "close",
            })
            response = conn.getresponse()
            if response.status in {301, 302, 303, 307, 308} and response.getheader("Location"):
                redirect = normalize_url(urljoin(url, response.getheader("Location")))
                if secure and urlsplit(redirect).scheme != "https":
                    raise ValueError("The source redirected to an insecure address.")
                url = redirect
                continue
            if response.status != 200:
                raise ValueError(f"The source returned HTTP {response.status}. Try its public HTML page or paste an excerpt.")
            if response.headers.get_content_type() not in content_types:
                if content_types == HTML_TYPES:
                    raise ValueError("This link does not serve a readable HTML page. Try the HTML version or paste an excerpt.")
                raise ValueError("The source did not return the expected content type.")
            size = response.getheader("Content-Length", "")
            if size.isdecimal() and int(size) > MAX_BYTES:
                raise ValueError("This page exceeds the 2 MB import limit. Paste the relevant excerpt instead.")
            chunks = bytearray()
            while len(chunks) <= MAX_BYTES:
                if time.monotonic() >= deadline:
                    raise TimeoutError
                chunk = response.read1(65536)
                if not chunk:
                    return url, bytes(chunks)
                chunks.extend(chunk)
            raise ValueError("This page exceeds the 2 MB import limit. Paste the relevant excerpt instead.")
        finally:
            conn.close()
    raise ValueError("The page redirected too many times.")


def plain(tag):
    return " ".join(tag.stripped_strings) if tag else ""


def extract(html, url, catalog):
    soup = BeautifulSoup(html, "html.parser")
    title_meta = soup.find("meta", attrs={"name": "citation_title"}) or soup.find("meta", property="og:title")
    root = soup.select_one("main, [role=main]") or soup.select_one("article") or soup.body or soup
    title = (title_meta.get("content", "") if title_meta else "") or plain(root.h1) or plain(soup.title)
    title = re.sub(r"\s+([.,;:])", r"\1", " ".join((title or urlsplit(url).hostname).split()))[:240]
    for tag in root.select("nav, script, style, noscript, template, footer, aside, form, [hidden], "
                           "[aria-hidden=true], .ltx_bibliography"):
        tag.decompose()
    ranked, fallback, seen = [], [], set()
    heading = "Page"
    for index, tag in enumerate(root.find_all(["h2", "h3", "h4", "h5", "p", "blockquote", "li"])):
        if tag.name.startswith("h"):
            heading = plain(tag) or heading
            continue
        if tag.name != "p" and tag.find("p"):
            continue
        section = "Abstract" if tag.find_parent(class_="ltx_abstract") else heading
        if SKIP.search(section):
            continue
        excerpt = re.sub(r"\s+([.,;:])", r"\1", " ".join(plain(tag).split()))
        if len(excerpt) < 60 or excerpt in seen:
            continue
        seen.add(excerpt)
        if len(excerpt) > 1700:
            excerpt = excerpt[:1699].rsplit(" ", 1)[0] + "…"
        anchor = tag.get("id")
        if not anchor:
            parent = tag.find_parent(["section", "div"], id=True)
            anchor = parent["id"] if parent else ""
        finding = {"section": section[:240], "excerpt": excerpt,
                   "url": url + ("#" + quote(anchor) if anchor else ""), "kind": "Source passage"}
        results = bool(ARTICLE_BODY.search(section))
        observation = bool(ACTOR.search(excerpt) and OUTCOME.search(excerpt))
        if len(excerpt) < 100 or not (results or observation or section == "Abstract"):
            fallback.append((0, index, finding))
            continue
        suggestions = routing.classify(catalog, excerpt)
        score = 5 * results + 4 * observation + min(3, len(suggestions["types"]))
        if section == "Abstract":
            score -= 3
        reported = observation and (RESULTS.search(section) or re.search(r"\bwe (?:found|observed|measured)\b", excerpt, re.I))
        if reported:
            score += 3
            if re.search(r"\b\d+(?:\.\d+)?\s*(?:%|percent)", excerpt):
                score += 2
        if re.search(r"related work|literature review|setup", section, re.I):
            score -= 4
        if reported:
            finding["kind"] = "Reported result"
        finding["suggestions"] = suggestions
        ranked.append((-score, index, finding))
    if not (ranked or fallback):
        raise ValueError("No readable passages were found on this page. Try a specific page or paste the relevant text.")
    counts, findings = {}, []
    for _, _, finding in sorted(ranked or fallback):
        key = finding["section"]
        if counts.get(key, 0) >= 2:
            continue
        counts[key] = counts.get(key, 0) + 1
        if "suggestions" not in finding:
            finding["suggestions"] = routing.classify(catalog, finding["excerpt"])
        findings.append(finding)
        if len(findings) == MAX_FINDINGS:
            break
    return {"title": title, "url": url, "findings": findings}
