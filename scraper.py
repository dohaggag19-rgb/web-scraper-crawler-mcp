from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup

USER_AGENT = "WebScraperCrawlerMCP/1.0"
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 5


def validate_url(url: str) -> str:
    """Validate an HTTP(S) URL and reject common local/private destinations."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("A non-empty URL is required.")
    url = url.strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Malformed URL or port.") from exc

    scheme = parts.scheme.lower()
    host = (parts.hostname or "").rstrip(".").lower()
    if scheme not in ("http", "https") or not host:
        raise ValueError("Only absolute HTTP(S) URLs are supported.")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URLs containing credentials are not allowed.")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid port.")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local network hostnames are not allowed.")

    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            records = socket.getaddrinfo(
                host, port or (443 if scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise ValueError(f"Hostname resolution failed: {host}") from exc
        addresses = [ipaddress.ip_address(record[4][0]) for record in records]

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Private or non-public destination addresses are not allowed.")

    return urlunsplit((scheme, parts.netloc, parts.path or "/", parts.query, ""))


def fetch_html(
    url: str,
    timeout: int = 20,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> tuple[str, str, str]:
    """Fetch bounded HTML, validating every redirect destination."""
    current_url = validate_url(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
    }

    for _ in range(MAX_REDIRECTS + 1):
        current_url = validate_url(current_url)
        with requests.get(
            current_url,
            headers=headers,
            timeout=(5, timeout),
            allow_redirects=False,
            stream=True,
        ) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                if not location:
                    raise ValueError("Redirect response has no Location header.")
                current_url = urljoin(current_url, location)
                continue

            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if not any(kind in content_type for kind in (
                "text/html", "application/xhtml+xml"
            )):
                raise ValueError(
                    f"Expected HTML, received: {content_type or 'unknown'}"
                )

            length = response.headers.get("Content-Length")
            if length:
                try:
                    if int(length) > max_bytes:
                        raise ValueError("Page exceeds the download size limit.")
                except ValueError as exc:
                    if str(exc) == "Page exceeds the download size limit.":
                        raise

            chunks = []
            total = 0
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("Page exceeds the download size limit.")
                chunks.append(chunk)

            encoding = response.encoding or "utf-8"
            return b"".join(chunks).decode(encoding, errors="replace"), response.url, content_type

    raise ValueError("Too many redirects.")


def scrape_url(
    url: str,
    timeout: int = 20,
    max_chars: int = 40000,
    include_links: bool = True,
) -> dict:
    """Extract readable text, metadata, headings, code blocks, and optional links."""
    if not isinstance(timeout, int) or not 1 <= timeout <= 120:
        raise ValueError("timeout must be between 1 and 120 seconds.")
    if not isinstance(max_chars, int) or not 100 <= max_chars <= 200000:
        raise ValueError("max_chars must be between 100 and 200000.")
    if not isinstance(include_links, bool):
        raise ValueError("include_links must be a boolean.")

    html, final_url, content_type = fetch_html(url, timeout=timeout)
    soup = BeautifulSoup(html, "html.parser")

    for element in soup(["script", "style", "noscript", "svg", "iframe", "form", "nav", "footer"]):
        element.decompose()

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    description = ""
    for tag in soup.find_all("meta"):
        name = (tag.get("name") or tag.get("property") or "").lower()
        if name in ("description", "og:description", "twitter:description"):
            description = (tag.get("content") or "").strip()
            if description:
                break

    headings = []
    for tag in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        text = tag.get_text(" ", strip=True)
        if text:
            headings.append({"level": int(tag.name[1]), "text": text[:1000]})

    code_blocks = []
    for tag in soup.find_all(["pre", "code"]):
        text = tag.get_text("\n", strip=True)
        if text:
            code_blocks.append(text[:5000])
        if len(code_blocks) >= 30:
            break

    main = soup.find("article") or soup.find("main") or soup.body or soup
    text = "\n".join(
        line.strip() for line in main.get_text("\n", strip=True).splitlines()
        if line.strip()
    )
    truncated = len(text) > max_chars
    text = text[:max_chars]

    links = []
    if include_links:
        seen = set()
        for tag in soup.find_all("a", href=True):
            href = urljoin(final_url, tag["href"].strip())
            parts = urlsplit(href)
            if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
                continue
            href = urlunsplit((parts.scheme.lower(), parts.netloc, parts.path, parts.query, ""))
            if href in seen:
                continue
            seen.add(href)
            links.append({"text": tag.get_text(" ", strip=True)[:500], "url": href})
            if len(links) >= 500:
                break

    return {
        "url": url,
        "final_url": final_url,
        "status": "ok",
        "content_type": content_type,
        "title": title,
        "description": description,
        "headings": headings[:200],
        "text": text,
        "truncated": truncated,
        "code_blocks": code_blocks,
        "links": links,
    }
