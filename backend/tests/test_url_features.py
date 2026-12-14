from app.services.url_features import extract_features
from app.services.neural_models import encode_url


def test_url_features_are_static_and_report_indicators():
    features, risks = extract_features("http://secure-account.example.test/login?verify=1")
    assert features["uses_https"] == 0
    assert features["suspicious_word_count"] >= 2
    assert "URL uses a non-HTTPS scheme" in risks


def test_url_rejects_invalid_hosts():
    try:
        extract_features("javascript:alert(1)")
    except ValueError:
        pass
    else:
        raise AssertionError("non-web URL should be rejected")


def test_bilstm_tokenizer_is_bounded_and_uses_zero_only_for_padding():
    tokens = encode_url("  https://example.test/login  ", max_length=20)
    assert tokens == [byte + 1 for byte in b"https://example.test"]
    assert all(1 <= token <= 256 for token in tokens)
    assert len(encode_url("https://example.test" + "a" * 500, max_length=32)) == 32
