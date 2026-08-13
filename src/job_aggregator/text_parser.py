"""HTML and text parsing utilities."""

import re
from typing import List, Optional


def extract_links(text: str) -> List[str]:
    """Extract URLs from text."""
    url_pattern = r"https?://[^\s]+"
    return re.findall(url_pattern, text)


def extract_emails(text: str) -> List[str]:
    """Extract email addresses from text."""
    email_pattern = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"
    return re.findall(email_pattern, text)


def extract_numbers(text: str) -> List[str]:
    """Extract numbers from text."""
    number_pattern = r"\d+\.?\d*"
    return re.findall(number_pattern, text)


def extract_hashtags(text: str) -> List[str]:
    """Extract hashtags from text."""
    hashtag_pattern = r"#\w+"
    return re.findall(hashtag_pattern, text)


def extract_mentions(text: str) -> List[str]:
    """Extract @mentions from text."""
    mention_pattern = r"@\w+"
    return re.findall(mention_pattern, text)


def remove_html(text: str) -> str:
    """Remove HTML tags from text."""
    clean_pattern = re.compile(r"<.*?>")
    return re.sub(clean_pattern, "", text)


def extract_text_between(text: str, start: str, end: str) -> Optional[str]:
    """Extract text between two delimiters."""
    pattern = re.escape(start) + r"(.*?)" + re.escape(end)
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1) if match else None


def get_line_count(text: str) -> int:
    """Count number of lines in text."""
    return len(text.split("\n"))


def get_word_count(text: str) -> int:
    """Count number of words in text."""
    return len(text.split())
