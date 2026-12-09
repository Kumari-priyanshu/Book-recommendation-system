
import pandas as pd

books = pd.read_csv("data/processed/books_clean.csv")
book_tags = pd.read_csv("data/raw/book_tags.csv")
tags = pd.read_csv("data/raw/tags.csv")

book_tags = book_tags.merge(tags, on="tag_id")

book_tags = book_tags.sort_values(
    by="count",
    ascending=False
)

top_tags = (
    book_tags.groupby("goodreads_book_id")["tag_name"]
    .apply(lambda x: list(x.head(10)))
    .reset_index()
)

books = books.merge(
    top_tags,
    on="goodreads_book_id",
    how="left"
)

test_books = [
    "Twilight (Twilight, #1)",
    "The Hobbit",
    "The Great Gatsby",
    "Of Mice and Men"
]

for title in test_books:

    result = books[books["title"] == title]

    if result.empty:
        print("Book not found:", title)
        continue

    row = result.iloc[0]

    print("\nBook:", row["title"])
    print("Author:", row["authors"])
    print("Tags:")

    for tag in row["tag_name"]:
        print("-", tag)

