import pytest

from solarr_plugin_api import http_origin


@pytest.mark.parametrize(
    ("first", "second"),
    (
        ("http://Example.com/path", "http://example.com:80/other?x=1"),
        ("https://example.com", "https://example.com:443/"),
        ("http://[0:0:0:0:0:0:0:1]/", "http://[::1]:80/"),
        ("https://bücher.example", "https://xn--bcher-kva.example:443"),
    ),
)
def test_http_origin_normalizes_recipient_identity(first: str, second: str) -> None:
    assert http_origin(first) == http_origin(second)


@pytest.mark.parametrize(
    "url",
    (
        "file:///private",
        "http:///missing",
        "http://user:secret@example.com",
        "http://example.com:99999",
        "http://example.com:0",
        "http://example.com:",
        "http://example.com\\@attacker.com",
        "http://exa\nmple.com",
        "http://[invalid]",
        "http://%65xample.com",
        " http://example.com",
    ),
)
def test_http_origin_rejects_ambiguous_recipients_without_echoing_urls(url: str) -> None:
    with pytest.raises(ValueError, match="^invalid HTTP destination$"):
        http_origin(url)
