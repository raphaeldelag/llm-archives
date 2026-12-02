#!/usr/bin/env python3
"""
Maryland Matters Daily Scraper

Scrapes the latest story from each category and adds them to a single
JSON file. Stories already in the file are kept, so daily runs build up
an archive. Designed to run daily via GitHub Actions.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup
import feedparser
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


CATEGORIES = {
    "politics": "https://marylandmatters.org/category/politics/feed/",
    "environment": "https://marylandmatters.org/category/environment/feed/",
    "health": "https://marylandmatters.org/category/health/feed/",
    "education": "https://marylandmatters.org/category/education/feed/",
    "justice": "https://marylandmatters.org/category/justice/feed/",
    "transportation": "https://marylandmatters.org/category/transportation/feed/",
    "work-economy": "https://marylandmatters.org/category/work-economy/feed/",
}

OUTPUT_FILE = Path(__file__).parent / "maryland_matters_posts.json"
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
})
# Added beyond the gist: retry transient rate limits and honor the server's Retry-After.
SESSION.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
    )),
)


def fetch_feed_entries(feed_url: str) -> list[feedparser.FeedParserDict]:
    """Fetch and parse one feed, retrying transient HTTP errors."""
    try:
        response = SESSION.get(feed_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching feed {feed_url}: {e}")
        return []
    return feedparser.parse(response.content).entries


def fetch_next_article(
    entries: list[feedparser.FeedParserDict], category_slug: str, stories: dict
) -> dict | None:
    """Choose the newest feed article that is not already archived."""
    # Unlike the gist's first-entry-only approach, skip duplicates so overlapping
    # category feeds can still contribute distinct stories.
    for entry in entries:
        article = {
            "title": entry.get("title", ""),
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "published_parsed": format_published_date(entry.get("published_parsed")),
            "summary": entry.get("summary", ""),
            # Added beyond the gist: RSS text is a fallback if the page is blocked.
            "rss_content": extract_feed_content(entry),
            "author": get_author(entry),
            "id": entry.get("link", ""),
            "categories": [cat.term for cat in entry.get("tags", [])],
        }
        existing = stories.get(article["id"])
        if existing:
            if category_slug not in existing["feed_categories"]:
                existing["feed_categories"].append(category_slug)
            continue
        if len(stories) >= 7:
            return None
        return article
    return None


def get_author(entry: feedparser.FeedParserDict) -> str:
    """Extract author from entry, checking multiple fields."""
    if hasattr(entry, "author"):
        return entry.author
    if hasattr(entry, "dc_creator"):
        return entry.dc_creator
    if hasattr(entry, "contributors"):
        contributors = entry.contributors
        if contributors:
            return contributors[0].get("name", "")
    return ""


def format_published_date(parsed_date) -> str:
    """Format parsed date to ISO format."""
    if parsed_date:
        return datetime(*parsed_date[:6]).isoformat()
    return ""


def extract_feed_content(entry: feedparser.FeedParserDict) -> str:
    """Extract full or extended text from an RSS entry's content field."""
    content_values = entry.get("content", [])
    if not content_values:
        return ""
    html = content_values[0].get("value", "")
    soup = BeautifulSoup(html, "html.parser")
    # Match the gist's extraction of section headings alongside paragraphs.
    paragraphs = [
        element.get_text().strip()
        for element in soup.find_all(["p", "h2", "h3", "h4"])
        if element.get_text().strip()
        and (element.name != "p" or not is_link_only(element))
    ]
    if paragraphs:
        return clean_content("\n\n".join(paragraphs))
    return clean_content(soup.get_text("\n\n").strip())


def fetch_full_content(article_url: str) -> str:
    """Fetch the article body from current and legacy page layouts."""
    try:
        response = SESSION.get(article_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching {article_url}: {e}")
        return ""

    soup = BeautifulSoup(response.content, "html.parser")
    # Use the gist's current-layout selector, retaining its legacy fallback.
    article_container = soup.select_one("#dataContent") or soup.find(
        "div", class_="articleContainer"
    )
    if not article_container:
        print(f"Could not find article content in {article_url}")
        return ""

    # The gist includes section headings as part of the article body.
    elements = [
        element.get_text().strip()
        for element in article_container.find_all(["p", "h2", "h3", "h4"])
        if element.get_text().strip()
        and (element.name != "p" or not is_link_only(element))
    ]
    content = clean_content("\n\n".join(elements))
    if not content:
        print(f"No article text found in {article_url}")
    return content


def fetch_story_content(article_data: dict) -> str:
    """Prefer the article page, falling back to the RSS content field."""
    content = fetch_full_content(article_data["link"])
    if content:
        return content
    content = article_data.get("rss_content", "")
    if content:
        print("  Using RSS content as fallback")
    return content


def is_link_only(paragraph) -> bool:
    """True for a paragraph that is nothing but a link, such as the
    related-story headlines Maryland Matters places inside articles."""
    link_text = "".join(a.get_text() for a in paragraph.find_all("a")).strip()
    return bool(link_text) and link_text == paragraph.get_text().strip()


def clean_content(text: str) -> str:
    """Drop the byline and States Newsroom footer that wrap every story.

    Left in, they make entity extraction report "Maryland Matters",
    "States Newsroom" and the editor's name for every story.
    """
    paragraphs = [
        p for p in text.split("\n\n")
        if not (p.startswith("by ") and ", Maryland Matters" in p)
        and not p.startswith("Maryland Matters is part of States Newsroom")
    ]
    return "\n\n".join(paragraphs)


def create_entry_json(article_data: dict, content_text: str, category_slug: str) -> dict:
    """Create JSON entry matching notus schema, plus the feed category it came from."""
    return {
        "title": article_data["title"],
        "link": article_data["link"],
        "published": article_data["published"],
        "published_parsed": article_data["published_parsed"],
        "summary": article_data["summary"],
        "content": content_text,
        "author": article_data["author"],
        "id": article_data["id"],
        "tags": article_data.get("categories", []),
        "feed_categories": [category_slug],
    }


def scrape_category(
    category_slug: str, feed_entries: list[feedparser.FeedParserDict], stories: dict
) -> bool:
    """Scrape a distinct latest story from one category and add it to `stories`."""
    print(f"Scraping {category_slug}...")

    article_data = fetch_next_article(feed_entries, category_slug, stories)

    if not article_data:
        print("  No new story to add from this feed")
        return bool(feed_entries)

    print(f"  Story: {article_data['title'][:50]}...")

    existing = stories.get(article_data["id"])
    if existing:
        if category_slug not in existing["feed_categories"]:
            existing["feed_categories"].append(category_slug)
        content_text = fetch_story_content(article_data)
        if content_text:
            existing["content"] = content_text
            print(f"  Refreshed full content ({len(content_text)} chars)")
        else:
            print(f"  Kept saved content (full content unavailable)")
        return True

    # Fetch full content
    content_text = fetch_story_content(article_data)

    if not content_text:
        # Fallback: use summary as content
        content_text = article_data.get("summary", "")
        print(f"  Using summary as content (full content unavailable)")
    else:
        print(f"  Fetched full content ({len(content_text)} chars)")

    stories[article_data["id"]] = create_entry_json(article_data, content_text, category_slug)
    return True


def load_existing() -> dict:
    """Load unique stories saved by earlier runs, keyed by article id."""
    if not OUTPUT_FILE.exists():
        return {}
    with open(OUTPUT_FILE, encoding="utf-8") as f:
        saved = json.load(f)
    stories = {}
    for story in saved:
        story.setdefault("feed_categories", [])
        story["content"] = clean_content(story.get("content", ""))
        existing = stories.get(story["id"])
        if existing:
            for category_slug in story["feed_categories"]:
                if category_slug not in existing["feed_categories"]:
                    existing["feed_categories"].append(category_slug)
        else:
            stories[story["id"]] = story
    return stories


def refresh_saved(
    stories: dict,
    feeds_by_category: dict[str, list[feedparser.FeedParserDict]],
) -> None:
    """Refresh saved text from article pages, falling back to RSS content."""
    stories_by_link = {}
    for story in stories.values():
        stories_by_link.setdefault(story["link"], []).append(story)

    rss_content_by_link = {}
    for entries in feeds_by_category.values():
        for entry in entries:
            link = entry.get("link", "")
            content_text = extract_feed_content(entry)
            if link and content_text:
                rss_content_by_link[link] = content_text

    for link, matching_stories in stories_by_link.items():
        print(f"Refreshing {matching_stories[0]['title'][:50]}...")
        content_text = fetch_full_content(link) or rss_content_by_link.get(link, "")
        if content_text:
            for story in matching_stories:
                story["content"] = content_text
        else:
            print("  Article and RSS content unavailable; keeping the saved text")


def main():
    """Main entry point.

    Run with --refresh to re-download the text of stories already saved.
    """
    stories = load_existing()
    count_before = len(stories)

    # Fetch each feed once and reuse it for refresh and category scraping.
    feeds_by_category = {
        category_slug: fetch_feed_entries(feed_url)
        for category_slug, feed_url in CATEGORIES.items()
    }

    refresh_saved(stories, feeds_by_category)

    total_scraped = 0
    for category_slug, feed_entries in feeds_by_category.items():
        try:
            if scrape_category(category_slug, feed_entries, stories):
                total_scraped += 1
        except Exception as e:
            print(f"Error scraping {category_slug}: {e}")

    # Newest first, like the WordPress API
    combined = sorted(stories.values(), key=lambda s: s["published_parsed"], reverse=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(combined, f, indent=2, ensure_ascii=False)

    print(f"\nTotal: Scraped {total_scraped}/{len(CATEGORIES)} categories")
    print(f"Added {len(stories) - count_before} new stories; "
          f"{len(combined)} stories in {OUTPUT_FILE.name}")

    if total_scraped == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
