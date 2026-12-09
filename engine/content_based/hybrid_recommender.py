
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from tag_cleaner import clean_tag_list


# Load data
books = pd.read_csv("data/processed/books_clean.csv")
book_tags = pd.read_csv("data/raw/book_tags.csv")
tags = pd.read_csv("data/raw/tags.csv")


# Combine tag information
book_tags = book_tags.merge(tags, on="tag_id")
book_tags = book_tags.sort_values("count", ascending=False)

top_tags = (
    book_tags.groupby("goodreads_book_id", sort=False)
    .head(30)
    .groupby("goodreads_book_id")["tag_name"]
    .apply(list)
    .reset_index()
)


# Attach tags to books
books = books.merge(
    top_tags,
    on="goodreads_book_id",
    how="left"
)

books["tag_name"] = books["tag_name"].apply(
    lambda x: clean_tag_list(x) if isinstance(x, list) else []
)

books["authors"] = books["authors"].fillna("")


# Create separate text features
books["clean_tags"] = books["tag_name"].apply(
    lambda x: " ".join(x)
)

books["author_features"] = books["authors"].str.lower()

# Generate TF-IDF matrices
tag_vectorizer = TfidfVectorizer(
    stop_words="english",
    max_features=20000
)

author_vectorizer = TfidfVectorizer(
    stop_words="english"
)

tag_matrix = tag_vectorizer.fit_transform(books["clean_tags"])
author_matrix = author_vectorizer.fit_transform(
    books["author_features"]
)


def recommend_books(book_title, top_n=5):

    matches = books[
        books["title"].str.lower() == book_title.lower()
    ]

    if matches.empty:
        print("Book not found!")
        return

    book_index = matches.index[0]

    # Calculate tag similarity
    tag_scores = cosine_similarity(
        tag_matrix[book_index],
        tag_matrix
    ).flatten()

    # Calculate author similarity
    author_scores = cosine_similarity(
        author_matrix[book_index],
        author_matrix
    ).flatten()

    # Combine scores
    final_scores = (
        0.80 * tag_scores +
        0.20 * author_scores
    )

    # Avoid recommending the same book
    final_scores[book_index] = -1

# Sort books by similarity score
recommendations = final_scores.argsort()[::-1]

print("\nRecommendations for:", book_title)
print("-" * 60)

selected_authors = set()
count = 0

for index in recommendations:

    recommended_book = books.iloc[index]

    # Get the primary author
    author = str(recommended_book["authors"])
    primary_author = author.split(",")[0].strip().lower()

    # Skip if this author is already recommended
    if primary_author in selected_authors:
        continue

    selected_authors.add(primary_author)

    print(
        recommended_book["title"],
        "| Author:",
        recommended_book["authors"],
        "| Score:",
        round(final_scores[index], 3)
    )

    count += 1

    if count == top_n:
        break


if __name__ == "__main__":

    recommend_books("Twilight (Twilight, #1)")
    recommend_books("The Hobbit")
    recommend_books("The Great Gatsby")

