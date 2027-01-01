"""Save a public web page as a document.

The address comes from a user but the request comes from the server, so this must never reach the server's own
network. Every host is resolved first, refused unless all its addresses are public, and then contacted at exactly
the address that was checked. Redirects go through the same check.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from ahsr.errors import BadRequest, PayloadTooLarge, Unavailable

MAX_REDIRECTS, TIMEOUT_S, MAX_PAGE_BYTES, MIN_TEXT = 5, 20, 5 * 1024 * 1024, 80
KINDS = {"text/html": ".md", "application/xhtml+xml": ".md", "text/markdown": ".md", "text/plain": ".txt", "application/pdf": ".pdf"}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
SOURCE_LINE = re.compile(r"^Source: (https?://\S+)$", re.M)


@dataclass
class WebPage:
    url: str
    name: str                # suggested file name
    data: bytes


def _bad(message: str) -> BadRequest:
    return BadRequest(message, code="invalid_link")


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.version == 6 and (ip in _NAT64 or ip.sixtofour or ip.teredo):       # these can wrap a private IPv4 address
        return False
    return ip.is_global and not ip.is_multicast


def check_url(raw: str, resolve=socket.getaddrinfo) -> tuple[str, str, str]:
    """Returns (address to contact, host, clean URL) or refuses."""
    url = (raw or "").strip()
    if "://" not in url:
        url = f"https://{url}"
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port
    except ValueError:
        raise _bad("That isn’t a valid web address.") from None
    if parts.scheme not in ("http", "https") or not host or len(url) > 2000 or re.search(r"[\s\x00-\x1f]", url):
        raise _bad("Use a web address that starts with http:// or https://.")
    if parts.username or parts.password or port not in (None, 80, 443):
        raise _bad("Addresses with a password or an unusual port aren’t supported.")
    try:
        host = host.encode("idna").decode() if not host.isascii() else host
        found = {i[4][0] for i in resolve(host, port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise _bad("That website couldn’t be found. Check the address.") from None
    if not found or not all(is_public(a) for a in found):
        raise _bad("That address is on a private network. Only public web pages can be added.")
    return sorted(found, key=lambda a: ":" in a)[0], host, parts._replace(fragment="").geturl()


def fetch(raw: str, max_pdf_bytes: int, resolve=socket.getaddrinfo, transport: httpx.BaseTransport | None = None) -> WebPage:
    deadline = time.monotonic() + TIMEOUT_S
    with httpx.Client(transport=transport, timeout=10, follow_redirects=False, trust_env=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            address, host, raw = check_url(raw, resolve)
            pinned = httpx.URL(raw).copy_with(host=address)
            request = client.build_request("GET", pinned, extensions={"sni_hostname": host}, headers={
                "Host": host, "User-Agent": "Mozilla/5.0 (compatible; DocumentReader/1.0)", "Accept": "text/html,text/markdown,text/plain,application/pdf"})
            try:
                response = client.send(request, stream=True)
                try:
                    if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("location"):
                        raw = urljoin(raw, response.headers["location"])
                        continue
                    if response.status_code in (401, 403, 429):
                        raise _bad("That website doesn’t let other programs read this page. Save it as a PDF and upload that instead.")
                    if response.status_code != 200:
                        raise _bad(f"The website answered with an error ({response.status_code}). Check the address.")
                    kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind not in KINDS:
                        raise _bad("Only web pages, text and PDF files can be added from a link.")
                    limit, data = max_pdf_bytes if kind == "application/pdf" else MAX_PAGE_BYTES, bytearray()
                    for block in response.iter_bytes():
                        data += block
                        if len(data) > limit:
                            raise PayloadTooLarge(f"That page is larger than {limit / 1048576:.0f} MB.", code="document_too_large")
                        if time.monotonic() > deadline:
                            raise Unavailable("The website took too long to answer.", code="link_timeout")
                    return _page(raw, kind, bytes(data), response.charset_encoding)
                finally:
                    response.close()
            except httpx.HTTPError as e:
                raise Unavailable("The website couldn’t be reached. Try again later.", code="link_unreachable") from e
    raise _bad("That address redirects too many times.")


def _page(url: str, kind: str, data: bytes, charset: str | None) -> WebPage:
    parts = urlsplit(url)
    last = re.sub(r"\.(html?|xhtml|php|aspx?|jsp|md|markdown|txt|pdf)$", "", parts.path.rstrip("/").rsplit("/", 1)[-1])
    fallback = last or (parts.hostname or "page")
    if KINDS[kind] != ".md":
        return WebPage(url, f"{fallback}{KINDS[kind]}", data)
    if kind == "text/markdown":
        text, title = data.decode(charset or "utf-8", errors="replace"), ""
        heading = re.search(r"^#\s+(.+?)\s*$", text, re.M)
        title = heading.group(1) if heading else fallback
        body = text.replace(heading.group(0), "", 1) if heading else text
    else:
        title, body = html_to_markdown(data, charset)
    if len(re.sub(r"\s+", "", body)) < MIN_TEXT:
        raise _bad("Almost no text was found on that page. It may need a login, or build its text with scripts.")
    title = (title or fallback)[:150]
    return WebPage(url, f"{title[:80]}.md", f"# {title}\n\nSource: {url}\n\n{body.strip()}\n".encode())


# ---- HTML to Markdown ----------------------------------------------------------------------------------------
SKIP = {"script", "style", "noscript", "template", "svg", "nav", "header", "footer", "aside", "button", "iframe", "dialog", "select"}
INLINE = {"a", "abbr", "b", "bdi", "bdo", "cite", "code", "data", "dfn", "em", "i", "kbd", "label", "mark", "q", "s", "samp", "small",
          "span", "strong", "sub", "sup", "time", "u", "var", "wbr", "font", "ins", "del", "tt", "img"}


def _tag(el) -> str:
    return el.tag.lower() if isinstance(el.tag, str) else ""


def _hidden(el) -> bool:
    return "hidden" in el.attrib or el.get("aria-hidden") == "true" or el.get("role") in ("navigation", "banner", "search")


def _inline(el) -> str:
    out = [el.text or ""]
    for kid in el:
        tag = _tag(kid)
        if tag == "br":
            out.append(" ")
        elif tag and tag not in SKIP and not _hidden(kid):
            inner = _inline(kid)
            out.append(f"`{inner.strip()}`" if tag == "code" and inner.strip() and "`" not in inner else inner)
        out.append(kid.tail or "")
    return "".join(out)


def _line(text: str) -> str:
    text = " ".join(text.replace("¶", " ").split())
    return f"\\{text}" if re.match(r"#{1,6}\s|```|~~~", text) else text         # text that only looks like Markdown


def _blocks(el, out: list[str]) -> None:
    run: list[str] = [el.text or ""]

    def flush() -> None:
        text = _line("".join(run))
        run.clear()
        if text:
            out.append(text)

    for kid in el:
        tag = _tag(kid)
        if not tag or tag in SKIP or _hidden(kid):
            pass
        elif tag in INLINE:
            inner = _inline(kid)
            run.append(f"`{inner.strip()}`" if tag == "code" and inner.strip() and "`" not in inner else inner)
        elif tag == "br":
            run.append(" ")
        else:
            flush()
            if re.fullmatch(r"h[1-6]", tag):
                text = _line(_inline(kid))
                if text:
                    out.append(f"{'#' * max(2, int(tag[1]))} {text}")
            elif tag == "pre":
                code = "".join(kid.itertext()).strip("\n")
                if code.strip():
                    out.append(f"```\n{code.replace('```', chr(39) * 3)}\n```")
            elif tag in ("ul", "ol"):
                items = []
                for n, li in enumerate((x for x in kid if _tag(x) == "li"), 1):
                    inner: list[str] = []
                    _blocks(li, inner)
                    if inner:
                        items.append(f"{'-' if tag == 'ul' else f'{n}.'} " + "\n  ".join(" ".join(inner).split("\n")) if "```" not in "".join(inner)
                                     else "\n\n".join(inner))
                if items:
                    out.append("\n".join(items))
            elif tag == "table":
                rows = [" | ".join(_line(_inline(c)) for c in r if _tag(c) in ("td", "th")) for r in kid.iter("tr")]
                if any(rows):
                    out.append("\n".join(r for r in rows if r.strip(" |")))
            else:
                _blocks(kid, out)
        run.append(kid.tail or "")
    flush()


def html_to_markdown(data: bytes, charset: str | None = None) -> tuple[str, str]:
    """(title, text). Menus, footers and scripts are left out."""
    from lxml import etree, html
    try:
        root = html.document_fromstring(data, parser=html.HTMLParser(encoding=charset, remove_comments=True, no_network=True))
    except (etree.ParserError, etree.XMLSyntaxError, LookupError, ValueError) as e:
        raise _bad("That page couldn’t be read.") from e
    title = _line(root.findtext(".//title") or "")
    main = next((m for path in (".//main", ".//*[@role='main']", ".//article", ".//body") for m in root.iterfind(path)
                 if len("".join(m.itertext()).strip()) >= MIN_TEXT), None)
    if main is None:
        return title, ""
    first = next((h for h in main.iter("h1")), None)
    if first is not None and _line(_inline(first)):
        title = _line(_inline(first)).replace("`", "")
        tail, parent = first.tail, first.getparent()
        if parent is not None:
            first.clear()                                       # it becomes the document's own heading
            first.tail = tail
    out: list[str] = []
    _blocks(main, out)
    return title.lstrip("\\"), "\n\n".join(out)
