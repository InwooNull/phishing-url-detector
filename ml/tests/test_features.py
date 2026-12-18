"""특징 추출 단위 테스트: 손으로 계산한 값과 맞는지 확인."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from url_features import extract_features, normalize_url, registered_domain  # noqa: E402


def f(url):
    return extract_features(normalize_url(url))


def test_normalize():
    assert normalize_url("www.Example.COM") == "http://www.example.com/"
    assert normalize_url("https://a.com/x#frag") == "https://a.com/x"
    assert normalize_url("https://a.com/경로 a") == "https://a.com/%EA%B2%BD%EB%A1%9C%20a"
    assert normalize_url("https://한글.kr/").startswith("https://xn--")


def test_registered_domain():
    assert registered_domain("login.paypal.co.uk") == "paypal.co.uk"
    assert registered_domain("a.b.example.com") == "example.com"
    assert registered_domain("192.168.0.1") == "192.168.0.1"


def test_ip_and_port():
    x = f("http://192.168.0.1:8080/x")
    assert x["has_ip"] == 1 and x["has_port"] == 1 and x["num_subdomains"] == 0


def test_www_not_counted_as_subdomain():
    assert f("https://www.example.com/")["num_subdomains"] == 0
    assert f("https://a.b.example.com/")["num_subdomains"] == 2


def test_typosquat():
    assert f("https://paypa1.com/")["typosquat"] == 1
    assert f("https://g00gle.com/")["typosquat"] == 1
    assert f("https://paypal.com/")["typosquat"] == 0
    assert f("https://www.google.com/")["typosquat"] == 0


def test_brand_not_official():
    assert f("https://paypal.com.secure-login.xyz/")["brand_not_official"] == 1
    assert f("https://www.paypal.com/signin")["brand_not_official"] == 0
    # 'purchase' 안의 'chase' 는 브랜드로 치지 않는다
    assert f("https://shop.example.com/purchase")["brand_not_official"] == 0


def test_free_hosting_and_shortener():
    assert f("https://abc.pages.dev/")["is_free_hosting"] == 1
    assert f("https://bit.ly/abc")["is_shortener"] == 1


def test_at_and_double_slash():
    x = f("https://user@evil.com/a//b")
    assert x["num_at"] == 1 and x["has_double_slash_path"] == 1
