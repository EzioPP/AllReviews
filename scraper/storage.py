import csv
import sqlite3
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, asdict

DB_PATH = Path(__file__).resolve().parent.parent / "reviews.db"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"


@dataclass
class Review:
    source: str          # "amazon" or "mercadolivre"
    product_name: str
    product_id: str      # ASIN or ML item ID
    title: str
    body: str
    rating: float
    date: str
    scraped_at: str = ""

    def __post_init__(self):
        if not self.scraped_at:
            self.scraped_at = datetime.now().isoformat()


def init_db(db_path: Path = DB_PATH):
    """Create the reviews table if it doesn't exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            product_name TEXT,
            product_id TEXT,
            title TEXT,
            body TEXT,
            rating REAL,
            date TEXT,
            scraped_at TEXT
        )
    """)
    conn.commit()
    conn.close()


def save_to_sqlite(reviews: list[Review], db_path: Path = DB_PATH):
    """Insert reviews into the SQLite database."""
    init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    for r in reviews:
        cursor.execute(
            """INSERT INTO reviews (source, product_name, product_id, title, body, rating, date, scraped_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (r.source, r.product_name, r.product_id, r.title, r.body, r.rating, r.date, r.scraped_at),
        )
    conn.commit()
    conn.close()


def save_to_csv(reviews: list[Review], source: str, product_id: str) -> Path:
    """Export reviews to a CSV file and return the path."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # Sanitize product_id for filename
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in product_id)
    filename = f"reviews_{source}_{safe_id}_{timestamp}.csv"
    filepath = OUTPUT_DIR / filename

    fieldnames = ["source", "product_name", "product_id", "title", "body", "rating", "date", "scraped_at"]
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in reviews:
            writer.writerow(asdict(r))

    return filepath


def save_reviews(reviews: list[Review], source: str, product_id: str) -> Path:
    """Save reviews to both SQLite and CSV. Returns the CSV path."""
    save_to_sqlite(reviews)
    csv_path = save_to_csv(reviews, source, product_id)
    return csv_path
