# Web Scraper + Crawler MCP

A Python MCP server exposing two tools:

- `scrape_webpage`: extract title, description, headings, readable text, code blocks, and links from a public HTML page.
- `crawl_website`: breadth-first crawl with page/depth limits, optional sitemap discovery, and robots.txt handling.

## Files

- `server.py` — MCP entry point and tool definitions.
- `scraper.py` — bounded HTML fetching and extraction.
- `crawler.py` — bounded site crawler.
- `requirements.txt` — Python dependencies.

## Local setup

Requires Python 3.10 or later.

```bash
python -m venv .venv
# Activate the virtual environment, then:
python -m pip install -r requirements.txt
python server.py
```

The server uses the MCP Python SDK's Streamable HTTP transport. For a hosting platform, use `python server.py` as the start command if that platform supports this transport. Confirm the platform's expected port/bind configuration before deployment.

## Tool defaults

- `scrape_webpage`: 20-second timeout, 40,000 characters, links included.
- `crawl_website`: 20 pages, depth 3, 0.5-second delay, same-host restriction enabled, sitemap discovery enabled, and robots.txt respected.

## Security and operational notes

- Use only public pages you are authorized to access. Respect site terms, robots.txt, rate limits, and copyright.
- The code rejects common private/local destinations and validates redirects, but application-level DNS checks alone are not a complete defense against DNS rebinding or every SSRF scenario. For production hosting, add network egress controls that block private, loopback, link-local, and metadata-service IP ranges.
- Crawling may take longer than a single scrape. Keep page, depth, response-size, timeout, and request-rate limits conservative.
- Do not commit credentials, access tokens, or environment secrets.
- The hosting provider must support MCP Streamable HTTP and provide a reachable HTTPS endpoint. OAuth is expected to be configured at the hosting/gateway layer; this repository does not implement an OAuth authorization server.

## License

No license has been selected. All rights remain with the copyright holder unless a license is added.
