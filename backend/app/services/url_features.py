import ipaddress
import math
import re
from urllib.parse import urlsplit

SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "ow.ly", "buff.ly"}
WORDS = {"login", "verify", "secure", "account", "update", "password", "wallet", "bank", "confirm"}


def extract_features(raw: str) -> tuple[dict, list[str]]:
    value = raw.strip()
    if len(value) > 2048 or any(ord(c) < 32 for c in value):
        raise ValueError("URL is invalid or too long")
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", value) and not re.match(r"^https?://", value, re.I):
        raise ValueError("Only HTTP and HTTPS URLs are supported")
    parsed = urlsplit(value if "://" in value else "https://" + value)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise ValueError("Enter a valid HTTP or HTTPS URL")
    try:
        ipaddress.ip_address(host.strip("[]"))
        is_ip = True
    except ValueError:
        is_ip = False
    entropy = 0.0
    if value:
        entropy = -sum(
            (value.count(c) / len(value)) * math.log2(value.count(c) / len(value))
            for c in set(value)
        )
    tokens = set(re.findall(r"[a-z]+", value.lower()))
    factors = []
    checks = {
        "URL contains an IP address instead of a domain": is_ip,
        "URL uses a non-HTTPS scheme": parsed.scheme != "https",
        "URL contains an @ symbol": "@" in value,
        "URL uses a known shortening domain": host in SHORTENERS,
        "URL contains multiple subdomains": len(host.split(".")) >= 4,
        "URL contains credential or verification terms": bool(tokens & WORDS),
        "URL is unusually long": len(value) > 100,
        "URL contains a hyphenated hostname": "-" in host,
        "URL has high character entropy": entropy > 4.2,
    }
    factors.extend(name for name, active in checks.items() if active)
    features = {
        "url_length": len(value),
        "host_length": len(host),
        "dot_count": value.count("."),
        "hyphen_count": value.count("-"),
        "digit_count": sum(c.isdigit() for c in value),
        "subdomain_count": max(0, len(host.split(".")) - 2),
        "has_ip": int(is_ip),
        "has_at": int("@" in value),
        "uses_https": int(parsed.scheme == "https"),
        "is_shortener": int(host in SHORTENERS),
        "suspicious_word_count": len(tokens & WORDS),
        "entropy": entropy,
        "path_length": len(parsed.path),
        "query_length": len(parsed.query),
    }
    return features, factors
