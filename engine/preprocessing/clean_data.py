
import pandas as pd
from pathlib import Path

# Project directories
RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")

# Create processed folder if it doesn't exist
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


def clean_books():

    books = pd.read_csv(RAW_DIR / "books.csv")

    # Remove duplicate book IDs
    books = books.drop_duplicates(subset="book_id")

    # Remove records without a title
    books = books.dropna(subset=["title"])

    # Fill missing original titles using the main title
    books["original_title"] = books["original_title"].fillna(
        books["title"]
    )

    # Save cleaned books
    books.to_csv(PROCESSED_DIR / "books_clean.csv", index=False)

    print("Books cleaned:", len(books))

    return books


def clean_ratings():

    ratings = pd.read_csv(RAW_DIR / "ratings.csv")

    # Remove rows with missing values
    ratings = ratings.dropna(
        subset=["user_id", "book_id", "rating"]
    )

    # Keep only valid ratings from 1 to 5
    ratings = ratings[
        ratings["rating"].between(1, 5)
    ]

    # Remove duplicate user-book rating pairs
    ratings = ratings.drop_duplicates(
        subset=["user_id", "book_id"],
        keep="last"
    )

    ratings.to_csv(
        PROCESSED_DIR / "ratings_clean.csv",
        index=False
    )

    print("Ratings cleaned:", len(ratings))

    return ratings


def main():

    print("Starting data preprocessing...\n")

    books = clean_books()
    ratings = clean_ratings()

    print("\nPreprocessing completed!")
    print("Books:", books.shape)
    print("Ratings:", ratings.shape)


if __name__ == "__main__":
    main()
