import re
from dataclasses import dataclass
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from rich.console import Console

from .storage import Review
from .utils import get_amazon_headers, random_delay, retry

console = Console()

BASE_URL = "https://www.amazon.com.br"


@dataclass
class AmazonProduct:
    title: str
    asin: str
    price: str
    rating: str
    url: str


def _parse_soup(html: str) -> BeautifulSoup:
    """Parse HTML and detect CAPTCHA."""
    soup = BeautifulSoup(html, "lxml")
    if soup.find("form", action=re.compile(r"validateCaptcha", re.I)):
        raise RuntimeError(
            "Amazon is showing a CAPTCHA. Try again later or use a different network."
        )
    return soup


@retry(max_attempts=3)
def _fetch_page(session: requests.Session, url: str) -> BeautifulSoup:
    """Fetch a page with requests and return parsed BeautifulSoup."""
    resp = session.get(url, headers=get_amazon_headers(), timeout=15)
    resp.raise_for_status()
    return _parse_soup(resp.text)


def search_products(keyword: str, max_results: int = 15) -> list[AmazonProduct]:
    """Search Amazon.com.br for products matching the keyword using Playwright."""
    products = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="pt-BR",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()
        url = f"{BASE_URL}/s?k={quote_plus(keyword)}"
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        random_delay(2.0, 3.0)
        html = page.content()
        browser.close()

    soup = _parse_soup(html)

    products = []
    items = soup.select('[data-component-type="s-search-result"]')

    for item in items[:max_results]:
        asin = item.get("data-asin", "")
        if not asin:
            continue

        # Title
        title_el = item.select_one("h2 a span") or item.select_one("h2 span")
        title = title_el.get_text(strip=True) if title_el else "N/A"

        # Price
        price_el = item.select_one(".a-price .a-offscreen")
        price = price_el.get_text(strip=True) if price_el else "N/A"

        # Rating
        rating_el = item.select_one("span.a-icon-alt")
        rating = rating_el.get_text(strip=True) if rating_el else "N/A"

        # URL
        link_el = item.select_one("h2 a")
        href = link_el["href"] if link_el and link_el.has_attr("href") else ""
        product_url = f"{BASE_URL}{href}" if href.startswith("/") else href

        products.append(AmazonProduct(
            title=title, asin=asin, price=price, rating=rating, url=product_url
        ))

    return products


def _extract_reviews_from_soup(soup: BeautifulSoup, product_name: str, asin: str) -> list[Review]:
    """Extract reviews from a parsed page."""
    reviews = []
    review_divs = soup.select('[data-hook="review"]')

    for div in review_divs:
        # Title: last span without a class inside the title link
        title = ""
        title_link = div.select_one('[data-hook="review-title"]')
        if title_link:
            spans = title_link.select("span")
            # The actual title is the last span (without the icon-alt class)
            for s in reversed(spans):
                classes = s.get("class", [])
                if "a-icon-alt" not in classes and "a-letter-space" not in classes:
                    title = s.get_text(strip=True)
                    break

        # Body
        body_el = div.select_one('[data-hook="review-body"] span')
        if not body_el:
            body_el = div.select_one('[data-hook="review-body"]')
        body = body_el.get_text(strip=True) if body_el else ""

        # Rating (e.g. "5,0 de 5 estrelas" -> 5.0)
        rating_el = div.select_one('[data-hook="review-star-rating"]')
        if not rating_el:
            rating_el = div.select_one('[data-hook="cmps-review-star-rating"]')
        rating = 0.0
        if rating_el:
            rating_text = rating_el.get_text(strip=True)
            match = re.search(r"(\d[.,]\d)", rating_text)
            if match:
                rating = float(match.group(1).replace(",", "."))

        # Date (e.g. "Avaliado no Brasil em 15 de janeiro de 2024")
        date_el = div.select_one('[data-hook="review-date"]')
        date_str = date_el.get_text(strip=True) if date_el else ""

        reviews.append(Review(
            source="amazon",
            product_name=product_name,
            product_id=asin,
            title=title,
            body=body,
            rating=rating,
            date=date_str,
        ))

    return reviews


def scrape_reviews(asin: str, product_name: str) -> list[Review]:
    """Scrape reviews from the Amazon product page.

    Amazon blocks /product-reviews/ for headless browsers, so we scrape
    the reviews visible on the product detail page (/dp/{ASIN}).
    This typically yields 8-13 top reviews per product.
    """
    all_reviews = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="pt-BR",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()

        console.print("  [dim]Loading product page...[/dim]")
        page.goto(f"{BASE_URL}/dp/{asin}", wait_until="domcontentloaded", timeout=30000)
        random_delay(2.0, 3.0)

        # Scroll down to ensure reviews section is loaded
        for _ in range(10):
            page.evaluate("window.scrollBy(0, window.innerHeight)")
            random_delay(0.3, 0.6)

        html = page.content()
        browser.close()

    try:
        soup = _parse_soup(html)
    except RuntimeError as e:
        if "CAPTCHA" in str(e):
            console.print("[yellow]⚠ CAPTCHA detected. Try again later or use a different network.[/yellow]")
            return []
        raise

    all_reviews = _extract_reviews_from_soup(soup, product_name, asin)

    console.print(f"  [green]✓ Collected {len(all_reviews)} reviews[/green]")
    return all_reviews
