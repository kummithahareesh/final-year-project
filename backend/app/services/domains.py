from urllib.parse import urlsplit

from tldextract import TLDExtract

_extract_domain = TLDExtract(suffix_list_urls=())


def registered_domain(raw_url: str) -> str:
    parsed = urlsplit(raw_url if "://" in raw_url else "https://" + raw_url)
    host = (parsed.hostname or "").lower()
    extracted = _extract_domain(host)
    return extracted.top_domain_under_public_suffix or host
