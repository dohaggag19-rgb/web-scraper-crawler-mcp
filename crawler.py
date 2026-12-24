from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from collections import deque
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests

from scraper import USER_AGENT, fetch_html, validate_url

MAX_SITEMAP_BYTES = 2 * 1024 * 1024
MAX_PAGES_HARD_LIMIT = 500
MAX_DEPTH_HARD_LIMIT = 20
MAX_QUEUED_URLS = 5000


def normalize_url(url: str) -> str:
    """Validate a URL and remove its fragment."""
    url = validate_url(url)
    parts = urlsplit(url)
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def same_host_url(url: str, host: str) -> bool:
    try:
        return (urlsplit(url).hostname or "").lower() == host.lower()
    except (AttributeError, TypeError):
        return False


def fetch_small_text(url: str, timeout: int = 15,
                     max_bytes: int = MAX_SITEMAP_BYTES) -> str:
    """Fetch a bounded text/XML document and validate redirect destinations."""
    current_url = validate_url(url)
    for _ in range(6):
        current_url = validate_url(current_url)
        with requests.get(
            current_url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/plain,application/xml,text/xml,*/*;q=0.5"},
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
            declared = response.headers.get("Content-Length")
            if declared:
                try:
                    if int(declared) > max_bytes:
                        raise ValueError("Document exceeds the download size limit.")
                except ValueError as exc:
                    if str(exc) == "Document exceeds the download size limit.":
                        raise
            chunks, total = [], 0
            for chunk in response.iter_content(chunk_size=32768):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("Document exceeds the download size limit.")
                chunks.append(chunk)
            return b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
    raise ValueError("Too many redirects.")


def get_robots_parser(start_url: str, timeout: int = 15):
    parts = urlsplit(start_url)
    robots_url = urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))
    try:
        content = fetch_small_text(robots_url, timeout=timeout, max_bytes=512 * 1024)
        parser = RobotFileParser()
        parser.set_url(robots_url)
        parser.parse(content.splitlines())
        return parser
    except (requests.RequestException, ValueError, OSError):
        # If robots.txt cannot be retrieved, the crawler proceeds; operators should
        # choose a stricter policy if their compliance requirements require fail-closed behavior.
        return None


def get_sitemap_urls(start_url: str, timeout: int = 15,
                     max_urls: int = 2000) -> list[str]:
    parts = urlsplit(start_url)
    origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
    candidates = [urljoin(origin, "/sitemap.xml")]
    try:
        robots_text = fetch_small_text(
            urljoin(origin, "/robots.txt"), timeout=timeout, max_bytes=512 * 1024
        )
        for line in robots_text.splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip().lower() == "sitemap" and value.strip():
                candidates.append(value.strip())
    except (requests.RequestException, ValueError, OSError):
        pass

    discovered, visited = [], set()
    queue = deque(candidates)
    while queue and len(discovered) < max_urls:
        try:
            sitemap_url = validate_url(queue.popleft())
        except ValueError:
            continue
        if sitemap_url in visited:
            continue
        visited.add(sitemap_url)
        try:
            root = ET.fromstring(fetch_small_text(sitemap_url, timeout=timeout))
        except (requests.RequestException, ValueError, ET.ParseError, OSError):
            continue
        root_name = root.tag.rsplit("}", 1)[-1].lower()
        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1].lower() != "loc":
                continue
            loc = (element.text or "").strip()
            if not loc:
                continue
            if root_name == "sitemapindex":
                if len(visited) + len(queue) < 50:
                    queue.append(loc)
            else:
                try:
                    discovered.append(normalize_url(loc))
                except ValueError:
                    continue
                if len(discovered) >= max_urls:
                    break
    return list(dict.fromkeys(discovered))


def crawl_site(
    start_url: str,
    max_pages: int = 200,
    max_depth: int = 5,
    delay: float = 0.5,
    timeout: int = 15,
    same_host: bool = False,
    use_sitemap: bool = True,
    respect_robots: bool = True,
) -> dict:
    """Crawl pages breadth-first, with hard bounds and optional same-host restriction."""
    if not isinstance(max_pages, int) or not 1 <= max_pages <= MAX_PAGES_HARD_LIMIT:
        raise ValueError(f"max_pages must be between 1 and {MAX_PAGES_HARD_LIMIT}.")
    if not isinstance(max_depth, int) or not 0 <= max_depth <= MAX_DEPTH_HARD_LIMIT:
        raise ValueError(f"max_depth must be between 0 and {MAX_DEPTH_HARD_LIMIT}.")
    if not isinstance(delay, (int, float)) or not 0 <= delay <= 5:
        raise ValueError("delay must be between 0 and 5 seconds.")
    if not isinstance(timeout, int) or not 1 <= timeout <= 120:
        raise ValueError("timeout must be between 1 and 120 seconds.")
    if not all(isinstance(flag, bool) for flag in (same_host, use_sitemap, respect_robots)):
        raise ValueError("same_host, use_sitemap, and respect_robots must be booleans.")

    start_url = normalize_url(start_url)
    start_host = urlsplit(start_url).hostname or ""
    robots = get_robots_parser(start_url, timeout) if respect_robots else None
    seeds = [start_url]
    if use_sitemap:
        seeds.extend(get_sitemap_urls(start_url, timeout))

    queue, queued = deque(), set()
    def enqueue(url: str, depth: int) -> None:
        if len(queued) >= MAX_QUEUED_URLS:
            return
        try:
            normalized = normalize_url(url)
        except ValueError:
            return
        if normalized in queued or (same_host and not same_host_url(normalized, start_host)):
            return
        queued.add(normalized)
        queue.append((normalized, depth))

    for url in seeds:
        enqueue(url, 0)

    pages, errors, visited = [], [], set()
    requests_made = 0
    while queue and len(pages) < max_pages:
        url, depth = queue.popleft()
        if url in visited:
            continue
        visited.add(url)

        if robots is not None:
            try:
                if not robots.can_fetch(USER_AGENT, url):
                    continue
            except Exception:
                continue

        if requests_made and delay:
            time.sleep(delay)
        requests_made += 1

        try:
            html, final_url, content_type = fetch_html(url, timeout=timeout)
            final_url = normalize_url(final_url)
            if same_host and not same_host_url(final_url, start_host):
                errors.append({"url": url, "error": "Redirected outside the requested hostname."})
                continue

            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "html.parser")
            for element in soup(["script", "style", "noscript", "svg", "iframe", "form"]):
                element.decompose()
            title = soup.title.get_text(" ", strip=True) if soup.title else ""
            main = soup.find("article") or soup.find("main") or soup.body or soup
            text = "\n".join(
                line.strip() for line in main.get_text("\n", strip=True).splitlines()
                if line.strip()
            )
            links, seen_links = [], set()
            for tag in soup.find_all("a", href=True):
                try:
                    href = normalize_url(urljoin(final_url, tag["href"].strip()))
                except ValueError:
                    continue
                if same_host and not same_host_url(href, start_host):
                    continue
                if href not in seen_links:
                    seen_links.add(href)
                    links.append(href)
                    if depth < max_depth:
                        enqueue(href, depth + 1)
                if len(links) >= 500:
                    break

            pages.append({
                "url": url,
                "final_url": final_url,
                "depth": depth,
                "title": title,
                "text": text[:20000],
                "truncated": len(text) > 20000,
                "links": links,
                "content_type": content_type,
            })
        except Exception as exc:
            errors.append({"url": url, "error": str(exc)[:1000]})

    return {
        "status": "ok",
        "start_url": start_url,
        "pages_crawled": len(pages),
        "requests_made": requests_made,
        "queue_remaining": len(queue),
        "pages": pages,
        "errors": errors[:100],
    }
