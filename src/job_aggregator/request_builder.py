"""HTTP request utilities."""

from typing import Optional, Dict, Any


class RequestBuilder:
    """Build HTTP requests."""

    def __init__(self, method: str = "GET", url: str = ""):
        """Initialize request builder."""
        self.method = method
        self.url = url
        self.headers: Dict[str, str] = {}
        self.params: Dict[str, Any] = {}
        self.json_data: Optional[Dict] = None
        self.timeout = 30

    def with_url(self, url: str) -> "RequestBuilder":
        """Set URL."""
        self.url = url
        return self

    def with_header(self, key: str, value: str) -> "RequestBuilder":
        """Add header."""
        self.headers[key] = value
        return self

    def with_auth(self, token: str, auth_type: str = "Bearer") -> "RequestBuilder":
        """Add authorization header."""
        self.headers["Authorization"] = f"{auth_type} {token}"
        return self

    def with_param(self, key: str, value: Any) -> "RequestBuilder":
        """Add query parameter."""
        self.params[key] = value
        return self

    def with_json(self, data: Dict) -> "RequestBuilder":
        """Set JSON body."""
        self.json_data = data
        self.headers["Content-Type"] = "application/json"
        return self

    def with_timeout(self, seconds: int) -> "RequestBuilder":
        """Set request timeout."""
        self.timeout = seconds
        return self

    def build(self) -> Dict[str, Any]:
        """Build request dictionary."""
        return {
            "method": self.method,
            "url": self.url,
            "headers": self.headers,
            "params": self.params,
            "json": self.json_data,
            "timeout": self.timeout,
        }


def create_get_request(url: str) -> RequestBuilder:
    """Create GET request builder."""
    return RequestBuilder("GET", url)


def create_post_request(url: str) -> RequestBuilder:
    """Create POST request builder."""
    return RequestBuilder("POST", url)
