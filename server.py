from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from scraper import scrape_url
from crawler import crawl_site

mcp = FastMCP(
    "web-scraper-crawler",
    instructions=(
        "Tools for extracting readable content from public webpages and "
        "crawling public websites. Only use URLs the caller is authorized to access."
    ),
)

@mcp.tool()
def scrape_webpage(
    url: str,
    timeout: int = 20,
    max_chars: int = 40000,
    include_links: bool = True,
) -> dict:
    """Extract a webpage's title, metadata, headings, readable text, code blocks, and links."""
    return scrape_url(
        url=url,
        timeout=timeout,
        max_chars=max_chars,
        include_links=include_links,
    )

@mcp.tool()
def crawl_website(
    start_url: str,
    max_pages: int = 20,
    max_depth: int = 3,
    delay: float = 0.5,
    timeout: int = 15,
    same_host: bool = True,
    use_sitemap: bool = True,
    respect_robots: bool = True,
) -> dict:
    """Crawl a bounded number of public pages; same-host crawling and robots.txt compliance default on."""
    return crawl_site(
        start_url=start_url,
        max_pages=max_pages,
        max_depth=max_depth,
        delay=delay,
        timeout=timeout,
        same_host=same_host,
        use_sitemap=use_sitemap,
        respect_robots=respect_robots,
    )

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
