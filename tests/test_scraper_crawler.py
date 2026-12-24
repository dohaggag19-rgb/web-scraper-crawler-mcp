import unittest
from unittest.mock import Mock, patch

import requests

import crawler
import scraper


class ValidateUrlTests(unittest.TestCase):
    def test_rejects_non_http_scheme(self):
        with self.assertRaises(ValueError):
            scraper.validate_url("file:///etc/passwd")

    def test_rejects_credentials(self):
        with self.assertRaises(ValueError):
            scraper.validate_url("https://user:pass@example.com/")

    def test_rejects_localhost(self):
        with self.assertRaises(ValueError):
            scraper.validate_url("http://localhost/")

    def test_rejects_private_ip(self):
        with self.assertRaises(ValueError):
            scraper.validate_url("http://127.0.0.1/")

    @patch("scraper.socket.getaddrinfo")
    def test_accepts_public_hostname_and_removes_fragment(self, getaddrinfo):
        getaddrinfo.return_value = [
            (2, 1, 6, "", ("93.184.216.34", 443))
        ]
        self.assertEqual(
            scraper.validate_url("https://example.com/path?q=1#section"),
            "https://example.com/path?q=1",
        )


class ScrapeUrlTests(unittest.TestCase):
    @patch("scraper.fetch_html")
    def test_extracts_title_description_headings_text_and_links(self, fetch_html):
        fetch_html.return_value = (
            """<!doctype html><html><head><title>Example title</title>
            <meta name="description" content="A description"></head><body>
            <nav>Navigation noise</nav><main><h1>Heading</h1>
            <p>Readable content</p><a href="/next">Next page</a>
            <script>hidden()</script></main></body></html>""",
            "https://example.com/",
            "text/html; charset=utf-8",
        )
        result = scraper.scrape_url("https://example.com/")
        self.assertEqual(result["title"], "Example title")
        self.assertEqual(result["description"], "A description")
        self.assertEqual(result["headings"][0]["text"], "Heading")
        self.assertIn("Readable content", result["text"])
        self.assertNotIn("hidden()", result["text"])
        self.assertEqual(result["links"][0]["url"], "https://example.com/next")

    def test_rejects_invalid_max_chars(self):
        with self.assertRaises(ValueError):
            scraper.scrape_url("https://example.com/", max_chars=99)


class CrawlSiteTests(unittest.TestCase):
    def test_rejects_page_limit_above_hard_cap(self):
        with self.assertRaises(ValueError):
            crawler.crawl_site("https://example.com/", max_pages=501)

    def test_rejects_negative_depth(self):
        with self.assertRaises(ValueError):
            crawler.crawl_site("https://example.com/", max_depth=-1)

    @patch("crawler.fetch_html")
    @patch("crawler.get_sitemap_urls", return_value=[])
    @patch("crawler.get_robots_parser", return_value=None)
    def test_crawls_start_page_and_discovers_same_host_link(
        self, _robots, _sitemap, fetch_html
    ):
        fetch_html.side_effect = [
            (
                "<html><head><title>Start</title></head><body>"
                "<main><p>Start text</p><a href='/next'>Next</a></main></body></html>",
                "https://example.com/",
                "text/html",
            ),
            (
                "<html><head><title>Next</title></head><body>"
                "<main><p>Next text</p></main></body></html>",
                "https://example.com/next",
                "text/html",
            ),
        ]
        with patch("crawler.time.sleep"):
            result = crawler.crawl_site(
                "https://example.com/", max_pages=2, max_depth=1,
                delay=0, same_host=True, use_sitemap=False, respect_robots=False,
            )
        self.assertEqual(result["pages_crawled"], 2)
        self.assertEqual(
            [page["title"] for page in result["pages"]], ["Start", "Next"]
        )
        self.assertEqual(result["requests_made"], 2)

    @patch("crawler.fetch_html")
    @patch("crawler.get_sitemap_urls", return_value=[])
    @patch("crawler.get_robots_parser", return_value=None)
    def test_records_fetch_errors_without_crashing(
        self, _robots, _sitemap, fetch_html
    ):
        fetch_html.side_effect = requests.Timeout("timed out")
        result = crawler.crawl_site(
            "https://example.com/", max_pages=1, use_sitemap=False,
            respect_robots=False,
        )
        self.assertEqual(result["pages_crawled"], 0)
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("timed out", result["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main()
