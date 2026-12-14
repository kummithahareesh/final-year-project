"""Static URL -> fixed-length byte sequence. Pure string processing: never touches the network.
Identical code is used for training and inference (ENCODING_VERSION is stored in the manifest).

v2 normalisation removes dataset-collection artefacts: the scheme (http/https) and a leading
'www.' are dropped, and the text is lower-cased, so the model must learn from host/path content."""

import re

ENCODING_VERSION = "url-bytes-v2"
MAX_LEN = 200
PAD, UNK_OFFSET = 0, 1  # byte b -> b + 1 ; vocab size 257
VOCAB_SIZE = 257
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*://")


def normalize_url(url: str) -> str:
    s = (url or "").strip().lower()
    s = _SCHEME.sub("", s)
    s = re.sub(r"^www\d*\.", "", s)
    return s.rstrip("/") if s.count("/") == 1 and s.endswith("/") else s


def encode_url(url: str, max_len: int = MAX_LEN) -> list[int]:
    b = normalize_url(url).encode("utf-8", errors="ignore")[:max_len]
    ids = [x + UNK_OFFSET for x in b]
    return ids + [PAD] * (max_len - len(ids))
