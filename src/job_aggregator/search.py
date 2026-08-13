"""Search utilities."""

from typing import List, Dict, Any


def tokenize(text: str) -> List[str]:
    """Tokenize text into words."""
    return text.lower().strip().split()


def normalize_query(query: str) -> str:
    """Normalize search query."""
    return query.lower().strip()


def calculate_relevance(query: str, text: str) -> float:
    """Calculate relevance score (0-1) for text to query."""
    query_tokens = tokenize(normalize_query(query))
    text_lower = text.lower()
    
    matches = sum(1 for token in query_tokens if token in text_lower)
    return matches / len(query_tokens) if query_tokens else 0


def filter_by_relevance(
    query: str,
    items: List[Dict[str, Any]],
    search_fields: List[str],
    min_relevance: float = 0.0,
) -> List[Dict[str, Any]]:
    """Filter items by relevance to query."""
    results = []
    
    for item in items:
        max_relevance = 0
        for field in search_fields:
            if field in item:
                text = str(item[field])
                relevance = calculate_relevance(query, text)
                max_relevance = max(max_relevance, relevance)
        
        if max_relevance >= min_relevance:
            results.append((item, max_relevance))
    
    # Sort by relevance descending
    results.sort(key=lambda x: x[1], reverse=True)
    return [item for item, _ in results]


def fuzzy_match(query: str, text: str) -> bool:
    """Simple fuzzy matching: all query chars must appear in text in order."""
    query = normalize_query(query)
    text = text.lower()
    
    query_idx = 0
    for char in text:
        if query_idx < len(query) and char == query[query_idx]:
            query_idx += 1
    
    return query_idx == len(query)
