"""Conservative HTTP(S) URL canonicalization for exact deduplication."""

from urllib.parse import urlsplit


class URLValidationError(ValueError):
    """Raised when a URL cannot safely be used as a canonical deduplication key."""


def canonicalize_url(url: str) -> str:
    """Return a conservative key without rewriting potentially meaningful data.

    The key lowercases scheme and hostname, removes the default port and
    fragment, and maps an empty path to /. It preserves non-default ports,
    path case and escaping, and the query string byte-for-byte (including
    parameter order and an explicitly empty query). It never removes tracking
    parameters, sorts query parameters, decodes escapes, or merges HTTP/HTTPS.
    URLs containing credentials, whitespace/control characters, invalid
    percent escapes, or a non-HTTP(S) scheme are rejected.
    """

    if not isinstance(url, str) or not url:
        raise URLValidationError("URL must be a non-empty string")
    if any(character.isspace() or ord(character) < 33 or ord(character) == 127 for character in url):
        raise URLValidationError("URL contains whitespace or control characters")
    if chr(92) in url:
        raise URLValidationError("URL contains a backslash")

    for index, character in enumerate(url):
        if character == "%":
            escape = url[index + 1 : index + 3]
            if len(escape) != 2 or any(
                digit not in "0123456789abcdefABCDEF" for digit in escape
            ):
                raise URLValidationError("URL contains an invalid percent escape")

    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        port = parsed.port
        has_query_delimiter = "?" in url.split("#", 1)[0]
    except ValueError as error:
        raise URLValidationError("URL is malformed") from error

    if scheme not in {"http", "https"} or not hostname:
        raise URLValidationError("URL must be absolute HTTP(S)")
    if parsed.username is not None or parsed.password is not None:
        raise URLValidationError("URLs containing credentials are not accepted")

    normalized_host = hostname.lower()
    if ":" in normalized_host:
        normalized_host = f"[{normalized_host}]"

    default_port = 80 if scheme == "http" else 443
    authority = normalized_host
    if port is not None and port != default_port:
        authority = f"{authority}:{port}"

    path = parsed.path or "/"
    query = f"?{parsed.query}" if has_query_delimiter else ""
    return f"{scheme}://{authority}{path}{query}"
