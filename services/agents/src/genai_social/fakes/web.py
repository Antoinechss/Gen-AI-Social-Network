"""Offline PageFetcher: the same canned page for every allowed URL.

Only used with the offline LLM. A real model must never be grounded on it.
"""

from genai_social.agents.tools.fetch import FetchedPage, check_url

CANNED_QUOTE = "This canned sentence stands in for a fact on a real page."


class CannedPages:
    async def fetch(self, url: str, domains: tuple[str, ...]) -> FetchedPage:
        check_url(url, domains)
        return FetchedPage(url, "Offline page", f"Offline page.\n{CANNED_QUOTE}")
