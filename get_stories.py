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


def fetch_latest_article(feed_url: str) -> dict | None:
    """Fetch only the latest article from RSS feed."""
    try:
        response = SESSION.get(feed_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"Error fetching feed {feed_url}: {e}")
        return None

    feed = feedparser.parse(response.content)

    if not feed.entries:
        return None

    # Get the first (most recent) entry
    entry = feed.entries[0]

    return {
        "title": entry.get("title", ""),
        "link": entry.get("link", ""),
        "published": entry.get("published", ""),
        "published_parsed": format_published_date(entry.get("published_parsed")),
        "summary": entry.get("summary", ""),
        "author": get_author(entry),
        "id": entry.get("link", ""),
        "categories": [cat.term for cat in entry.get("tags", [])],
    }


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


def fetch_full_content(article_url: str) -> str:
    """Fetch full article content using BeautifulSoup to extract articleContainer."""
    try:
        response = SESSION.get(article_url, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')

        # Find the article content in articleContainer div
        article_container = soup.find('div', class_='articleContainer')
        if article_container:
            paragraphs = [
                p.get_text().strip()
                for p in article_container.find_all('p')
                if p.get_text().strip() and not is_link_only(p)
            ]
            return clean_content('\n\n'.join(paragraphs))

        return ""
    except Exception as e:
        print(f"Error fetching {article_url}: {e}")
        return ""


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


def scrape_category(category_slug: str, feed_url: str, stories: dict) -> bool:
    """Scrape the latest story from one category and add it to `stories`."""
    print(f"Scraping {category_slug}...")

    article_data = fetch_latest_article(feed_url)

    if not article_data:
        print(f"  No articles found in feed")
        return False

    print(f"  Latest: {article_data['title'][:50]}...")

    # The same story can lead more than one category, or already be saved
    existing = stories.get(article_data["id"])
    if existing:
        if category_slug not in existing["feed_categories"]:
            existing["feed_categories"].append(category_slug)
        print(f"  Already saved; skipping download")
        return True

    # Fetch full content
    content_text = fetch_full_content(article_data["link"])

    if not content_text:
        # Fallback: use summary as content
        content_text = article_data.get("summary", "")
        print(f"  Using summary as content (full content unavailable)")
    else:
        print(f"  Fetched full content ({len(content_text)} chars)")

    stories[article_data["id"]] = create_entry_json(article_data, content_text, category_slug)
    return True


def load_existing() -> dict:
    """Load stories saved by earlier runs, keyed by id."""
    if not OUTPUT_FILE.exists():
        return {}
    with open(OUTPUT_FILE, encoding="utf-8") as f:
        saved = json.load(f)
    for story in saved:
        story.setdefault("feed_categories", [])
        story["content"] = clean_content(story["content"])
    return {story["id"]: story for story in saved}


def refresh_saved(stories: dict) -> None:
    """Download the text of every saved story again, using the current cleanup."""
    for story in stories.values():
        print(f"Refreshing {story['title'][:50]}...")
        content_text = fetch_full_content(story["link"])
        if content_text:
            story["content"] = content_text
        else:
            print("  Couldn't fetch; keeping the saved text")


def main():
    """Main entry point.

    Run with --refresh to re-download the text of stories already saved.
    """
    stories = load_existing()
    count_before = len(stories)

    if "--refresh" in sys.argv:
        refresh_saved(stories)

    total_scraped = 0
    for category_slug, feed_url in CATEGORIES.items():
        try:
            if scrape_category(category_slug, feed_url, stories):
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
