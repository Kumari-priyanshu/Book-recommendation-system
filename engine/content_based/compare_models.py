
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

books = pd.read_csv("data/processed/books_clean.csv")
book_tags = pd.read_csv("data/raw/book_tags.csv")
tags = pd.read_csv("data/raw/tags.csv")

# Prepare tags
book_tags = book_tags.merge(tags, on="tag_id")
book_tags = book_tags.sort_values("count", ascending=False)

top_tags = (
    book_tags.groupby("goodreads_book_id")["tag_name"]
    .apply(lambda x: " ".join(x.head(10)))
    .reset_index()
)

books = books.merge(top_tags, on="goodreads_book_id", how="left")
books["tag_name"] = books["tag_name"].fillna("")
books["authors"] = books["authors"].fillna("")

# Build three feature sets
books["model_1"] = (
    books["title"] + " " +
    books["authors"] + " " +
    books["tag_name"]
)

books["model_2"] = books["tag_name"]

books["model_3"] = (
    books["authors"] + " " +
    books["authors"] + " " +
    books["tag_name"]
)

test_books = [
    "Twilight (Twilight, #1)",
    "The Hobbit",
    "The Great Gatsby"
]

for model_name in ["model_1", "model_2", "model_3"]:

    vectorizer = TfidfVectorizer(
        stop_words="english",
        max_features=20000
    )

    matrix = vectorizer.fit_transform(books[model_name])

    print("\n\n==========", model_name, "==========")

    for title in test_books:

        matches = books[books["title"] == title]

        if matches.empty:
            continue

        index = matches.index[0]

        scores = cosine_similarity(
            matrix[index],
            matrix
        ).flatten()

        similar = scores.argsort()[::-1]

        print("\nRecommendations for:", title)

        count = 0

        for i in similar:
            if i == index:
                continue

            print(
                books.iloc[i]["title"],
                "|",
                books.iloc[i]["authors"],
                "| Score:",
                round(scores[i], 3)
            )

            count += 1

            if count == 5:
                break

