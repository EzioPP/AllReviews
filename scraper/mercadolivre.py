import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright, Page, TimeoutError as PwTimeout
from rich.console import Console

from .storage import Review
from .utils import random_delay

console = Console()

SEARCH_URL = "https://lista.mercadolivre.com.br"


@dataclass
class MLProduct:
    title: str
    item_id: str
    price: str
    rating: str
    url: str  # resolved URL, not tracking URL


def _extract_item_id(url: str) -> str:
    """Extract the Mercado Livre item ID from a product URL."""
    match = re.search(r"(MLB\d+)", url, re.I)
    return match.group(1) if match else ""


def search_products(keyword: str, max_results: int = 15) -> list[MLProduct]:
    """Search Mercado Livre and resolve real product URLs by clicking each result."""
    products = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="pt-BR",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()
        url = f"{SEARCH_URL}/{quote_plus(keyword)}"
        page.goto(url, wait_until="domcontentloaded", timeout=30000)

        try:
            page.wait_for_selector(".ui-search-layout__item", timeout=10000)
        except PwTimeout:
            console.print("[yellow]No search results found.[/yellow]")
            browser.close()
            return []

        random_delay(1.0, 2.0)

        items = page.query_selector_all(".ui-search-layout__item")
        count = min(len(items), max_results)

        for idx in range(count):
            # Re-query items each time since the page may have changed after going back
            items = page.query_selector_all(".ui-search-layout__item")
            if idx >= len(items):
                break

            item = items[idx]

            # Get title before navigating
            title_el = item.query_selector(
                ".ui-search-item__title, "
                "h2.ui-search-item__title, "
                "a.poly-component__title"
            )
            title = title_el.inner_text().strip() if title_el else "N/A"

            # Get price
            price_el = item.query_selector(".andes-money-amount__fraction")
            price = f"R$ {price_el.inner_text().strip()}" if price_el else "N/A"

            # Click the product link to resolve the tracking URL
            link_el = item.query_selector("a.poly-component__title, a[href*='MLB']")
            if not link_el:
                continue

            console.print(f"  [dim]Resolving product {idx + 1}/{count}...[/dim]", end="\r")
            link_el.click()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
                random_delay(1.0, 2.0)
            except PwTimeout:
                page.go_back()
                continue

            real_url = page.url
            item_id = _extract_item_id(real_url)

            # Get rating from the product page (more reliable)
            rating_el = page.query_selector(".ui-pdp-review__rating")
            rating = rating_el.inner_text().strip() if rating_el else "N/A"

            products.append(MLProduct(
                title=title,
                item_id=item_id,
                price=price,
                rating=rating,
                url=real_url,
            ))

            # Go back to search results
            page.go_back()
            try:
                page.wait_for_selector(".ui-search-layout__item", timeout=10000)
                random_delay(0.5, 1.0)
            except PwTimeout:
                break

        console.print(f"  [green]✓ Found {len(products)} products[/green]    ")
        browser.close()

    return products


def _extract_reviews_from_page(page: Page) -> list[dict]:
    """Extract reviews from the current ML product page."""
    reviews = []
    cards = page.query_selector_all(
        "article.ui-review-capability-comments__comment"
    )

    for card in cards:
        # Rating: from the visually-hidden paragraph "Avaliação X de 5"
        rating = 0.0
        rating_el = card.query_selector("p.andes-visually-hidden")
        if rating_el:
            text = rating_el.inner_text().strip()
            match = re.search(r"(\d(?:[.,]\d)?)\s*de\s*5", text)
            if match:
                rating = float(match.group(1).replace(",", "."))

        # Date: span with the date class
        date_str = ""
        date_el = card.query_selector(
            "span.ui-review-capability-comments__comment__date"
        )
        if date_el:
            date_str = date_el.inner_text().strip()

        # Body: the content paragraph
        body = ""
        body_el = card.query_selector(
            "p.ui-review-capability-comments__comment__content"
        )
        if body_el:
            body = body_el.inner_text().strip()

        # ML reviews typically don't have separate titles
        title = ""

        if body or rating > 0:
            reviews.append({
                "title": title,
                "body": body,
                "rating": rating,
                "date": date_str,
            })

    return reviews


def scrape_reviews(product_url: str, item_id: str, product_name: str) -> list[Review]:
    """Scrape reviews from a Mercado Livre product page."""
    all_reviews = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            locale="pt-BR",
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()

        console.print("  [dim]Loading product page...[/dim]")
        page.goto(product_url, wait_until="domcontentloaded", timeout=30000)
        random_delay(2.0, 3.0)

        # Scroll down fully to load lazy review content
        for _ in range(20):
            page.evaluate("window.scrollBy(0, window.innerHeight)")
            random_delay(0.3, 0.5)

        # Try clicking "see all opinions" link if present
        see_all = page.query_selector(
            "a[href*='opiniones'], "
            "a.ui-pdp-review__label, "
            "[class*='see-all-opinions']"
        )
        if see_all:
            try:
                see_all.scroll_into_view_if_needed()
                random_delay(0.3, 0.5)
                see_all.click()
                page.wait_for_load_state("domcontentloaded", timeout=10000)
                random_delay(2.0, 3.0)
                # Scroll again after clicking
                for _ in range(10):
                    page.evaluate("window.scrollBy(0, window.innerHeight)")
                    random_delay(0.3, 0.5)
            except (PwTimeout, Exception):
                pass  # Continue with what we have

        page_num = 1
        max_pages = 50
        seen_bodies = set()

        while page_num <= max_pages:
            console.print(
                f"  [dim]Scraping reviews page {page_num}...[/dim]", end="\r"
            )

            page_reviews = _extract_reviews_from_page(page)

            # Deduplicate by body text (pagination may show overlapping reviews)
            new_reviews = []
            for r in page_reviews:
                key = r["body"][:100] if r["body"] else f"rating-{r['rating']}-{r['date']}"
                if key not in seen_bodies:
                    seen_bodies.add(key)
                    new_reviews.append(r)

            if not new_reviews:
                if page_num == 1 and not all_reviews:
                    console.print(
                        "  [yellow]No reviews found on this product page.[/yellow]"
                    )
                break

            for r in new_reviews:
                all_reviews.append(Review(
                    source="mercadolivre",
                    product_name=product_name,
                    product_id=item_id,
                    title=r["title"],
                    body=r["body"],
                    rating=r["rating"],
                    date=r["date"],
                ))

            # Try pagination
            next_btn = page.query_selector(
                "li.andes-pagination__button--next a, "
                "button.andes-pagination__arrow-title--next, "
                "[class*='pagination'] [class*='next'] a"
            )
            if next_btn and next_btn.is_visible():
                try:
                    next_btn.scroll_into_view_if_needed()
                    next_btn.click()
                    page.wait_for_load_state("domcontentloaded", timeout=10000)
                    random_delay(2.0, 4.0)
                    # Scroll to load lazy content
                    for _ in range(5):
                        page.evaluate("window.scrollBy(0, window.innerHeight)")
                        random_delay(0.3, 0.5)
                    page_num += 1
                except (PwTimeout, Exception):
                    break
            else:
                break

        browser.close()

    console.print(f"  [green]✓ Collected {len(all_reviews)} reviews[/green]")
    return all_reviews
