
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel


# Load datasets
books = pd.read_csv("data/processed/books_clean.csv")
book_tags = pd.read_csv("data/raw/book_tags.csv")
tags = pd.read_csv("data/raw/tags.csv")


# Connect tag IDs with tag names
book_tags = book_tags.merge(
    tags,
    on="tag_id",
    how="inner"
)


# Sort tags by frequency
book_tags = book_tags.sort_values(
    by="count",
    ascending=False
)


# Select top 10 tags for every book
top_tags = (
    book_tags.groupby("goodreads_book_id")["tag_name"]
    .apply(lambda x: " ".join(x.head(10)))
    .reset_index()
)


# Merge tags with book information
books = books.merge(
    top_tags,
    on="goodreads_book_id",
    how="left"
)


# Handle missing values
books["tag_name"] = books["tag_name"].fillna("")
books["authors"] = books["authors"].fillna("")


# Combine book features
books["features"] = (
    books["title"] + " " +
    books["authors"] + " " +
    books["tag_name"]
)


# Convert text into TF-IDF vectors
vectorizer = TfidfVectorizer(
    stop_words="english",
    max_features=20000
)

tfidf_matrix = vectorizer.fit_transform(
    books["features"]
)


# Recommendation function
def recommend_books(book_title, top_n=5):

    matches = books[
        books["title"].str.lower() == book_title.lower()
    ]

    if matches.empty:
        print("Book not found!")
        return

    book_index = matches.index[0]

    # Calculate similarity with all books
    scores = linear_kernel(
        tfidf_matrix[book_index],
        tfidf_matrix
    ).flatten()

    # Sort books by similarity
    similar_books = sorted(
        enumerate(scores),
        key=lambda x: x[1],
        reverse=True
    )

    print("\nRecommendations for:", book_title)
    print("-" * 50)

    count = 0

    for index, score in similar_books:

        # Skip the original book
        if index == book_index:
            continue

        print(
            books.iloc[index]["title"],
            "| Author:",
            books.iloc[index]["authors"],
            "| Similarity:",
            round(score, 3)
        )

        count += 1

        if count == top_n:
            break


if __name__ == "__main__":
    recommend_books("The Hunger Games (The Hunger Games, #1)")
