#!/usr/bin/env python3
"""AllReviews — Scrape product reviews from Amazon.com.br and Mercado Livre."""

from rich.console import Console
from rich.table import Table
from rich.prompt import Prompt, IntPrompt
from rich.panel import Panel

from scraper import amazon, mercadolivre
from scraper.storage import save_reviews

console = Console()


def show_banner():
    console.print(Panel.fit(
        "[bold cyan]AllReviews[/bold cyan]\n"
        "[dim]Scrape product reviews from Amazon.com.br & Mercado Livre[/dim]",
        border_style="cyan",
    ))


def choose_platform() -> str:
    console.print("\n[bold]Choose platform:[/bold]")
    console.print("  [1] Amazon.com.br")
    console.print("  [2] Mercado Livre")
    console.print("  [3] Exit")
    choice = IntPrompt.ask("\nOption", choices=["1", "2", "3"], default=1)
    return {1: "amazon", 2: "mercadolivre", 3: "exit"}[choice]


def display_amazon_products(products: list[amazon.AmazonProduct]):
    table = Table(title="Search Results — Amazon.com.br", show_lines=True)
    table.add_column("#", style="bold", width=4)
    table.add_column("Product", max_width=60)
    table.add_column("Price", style="green")
    table.add_column("Rating", style="yellow")
    table.add_column("ASIN", style="dim")

    for i, p in enumerate(products, 1):
        table.add_row(str(i), p.title, p.price, p.rating, p.asin)

    console.print(table)


def display_ml_products(products: list[mercadolivre.MLProduct]):
    table = Table(title="Search Results — Mercado Livre", show_lines=True)
    table.add_column("#", style="bold", width=4)
    table.add_column("Product", max_width=60)
    table.add_column("Price", style="green")
    table.add_column("Rating", style="yellow")
    table.add_column("ID", style="dim")

    for i, p in enumerate(products, 1):
        table.add_row(str(i), p.title, p.price, p.rating, p.item_id)

    console.print(table)


def display_summary(reviews, source: str, csv_path):
    if not reviews:
        console.print("[yellow]No reviews were collected.[/yellow]")
        return

    ratings = [r.rating for r in reviews if r.rating > 0]
    avg_rating = sum(ratings) / len(ratings) if ratings else 0

    console.print(Panel(
        f"[bold green]Scraping complete![/bold green]\n\n"
        f"  Source:        {source}\n"
        f"  Total reviews: {len(reviews)}\n"
        f"  Avg rating:    {avg_rating:.1f} / 5.0\n"
        f"  CSV saved:     {csv_path}\n"
        f"  SQLite:        reviews.db",
        title="Summary",
        border_style="green",
    ))


def run_amazon():
    keyword = Prompt.ask("\n[bold]Search keyword[/bold]")
    if not keyword.strip():
        return

    console.print(f"\n[dim]Searching Amazon.com.br for '{keyword}'...[/dim]")
    products = amazon.search_products(keyword)

    if not products:
        console.print("[red]No products found. Try a different keyword.[/red]")
        return

    display_amazon_products(products)

    choice = IntPrompt.ask(
        "\nSelect a product number (0 to cancel)",
        default=0,
    )
    if choice < 1 or choice > len(products):
        return

    product = products[choice - 1]
    console.print(f"\n[bold]Scraping reviews for:[/bold] {product.title}")

    reviews = amazon.scrape_reviews(product.asin, product.title)
    if reviews:
        csv_path = save_reviews(reviews, "amazon", product.asin)
        display_summary(reviews, "Amazon.com.br", csv_path)
    else:
        console.print("[yellow]No reviews found for this product.[/yellow]")


def run_mercadolivre():
    keyword = Prompt.ask("\n[bold]Search keyword[/bold]")
    if not keyword.strip():
        return

    console.print(f"\n[dim]Searching Mercado Livre for '{keyword}'...[/dim]")
    products = mercadolivre.search_products(keyword)

    if not products:
        console.print("[red]No products found. Try a different keyword.[/red]")
        return

    display_ml_products(products)

    choice = IntPrompt.ask(
        "\nSelect a product number (0 to cancel)",
        default=0,
    )
    if choice < 1 or choice > len(products):
        return

    product = products[choice - 1]
    console.print(f"\n[bold]Scraping reviews for:[/bold] {product.title}")

    reviews = mercadolivre.scrape_reviews(product.url, product.item_id, product.title)
    if reviews:
        csv_path = save_reviews(reviews, "mercadolivre", product.item_id)
        display_summary(reviews, "Mercado Livre", csv_path)
    else:
        console.print("[yellow]No reviews found for this product.[/yellow]")


def main():
    show_banner()

    while True:
        platform = choose_platform()
        if platform == "exit":
            console.print("\n[dim]Bye![/dim]")
            break
        elif platform == "amazon":
            try:
                run_amazon()
            except Exception as e:
                console.print(f"[red]Error: {e}[/red]")
        elif platform == "mercadolivre":
            try:
                run_mercadolivre()
            except Exception as e:
                console.print(f"[red]Error: {e}[/red]")


if __name__ == "__main__":
    main()
