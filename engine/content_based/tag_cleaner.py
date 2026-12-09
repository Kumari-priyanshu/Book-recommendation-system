
import re

# Tags that don't provide meaningful book information
NOISE_TAGS = {
    "favorites",
    "favourites",
    "owned",
    "books-i-own",
    "to-read",
    "read",
    "currently-reading",
    "fiction",
    "classic",
    "classics"
}

# Normalize tags that mean the same thing
TAG_NORMALIZATION = {
    "ya": "young-adult",
    "sci-fi": "science-fiction",
    "nonfiction": "non-fiction",
    "favourites": "favorites"
}


def clean_tag(tag):

    tag = str(tag).lower().strip()

    # Replace spaces with hyphens
    tag = re.sub(r"\s+", "-", tag)

    # Normalize similar tags
    tag = TAG_NORMALIZATION.get(tag, tag)

    # Remove unwanted tags
    if tag in NOISE_TAGS:
        return None

    return tag


def clean_tag_list(tag_list):

    cleaned = []

    for tag in tag_list:

        result = clean_tag(tag)

        if result is not None and result not in cleaned:
            cleaned.append(result)

    return cleaned


if __name__ == "__main__":

    sample = [
        "favorites",
        "young-adult",
        "ya",
        "fiction",
        "vampires",
        "to-read",
        "paranormal"
    ]

    print("Original tags:", sample)
    print("Cleaned tags:", clean_tag_list(sample))

