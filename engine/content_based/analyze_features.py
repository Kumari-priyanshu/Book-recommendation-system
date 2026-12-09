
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
    .apply(lambda x: " ".join(x.head(10)))
    .reset_index()
)

books = books.merge(
    top_tags,
    on="goodreads_book_id",
    how="left"
)

books["tag_name"] = books["tag_name"].fillna("")

# Inspect selected books
for title in [
    "Twilight (Twilight, #1)",
    "The Hobbit",
    "The Great Gatsby"
]:

    result = books[books["title"] == title]

    if not result.empty:
        row = result.iloc[0]

        print("\nBook:", row["title"])
        print("Author:", row["authors"])
        print("Tags:", row["tag_name"])

