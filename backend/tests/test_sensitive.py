"""What may not leave a workspace by mistake, and what is harmless although it looks alike"""

import time

import pytest

from app.processing import sensitive


def kinds(text, terms=()):
    return {x.kind for x in sensitive.find(text, terms)}


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Ask jane.doe@example.com for it", "E-mail address"),
        ("The vehicle WVWZZZ1JZ3W386752 has it", "Vehicle identification number"),
        ("Log in at 10.20.30.40", "Internal address"),
        ("DoIP gateway 192.168.0.12:13400", "Internal address"),
        ("See \\\\server01\\traces\\a.blf", "Internal address"),
        ("https://wiki.example.corp/x", "Internal address"),
        ("Password: hunter22", "Password"),
        ("api_key=abcdef123456", "Password"),
        ("密码：abc12345", "Password"),
        ("ghp_" + "a1B2" * 9, "Key or token"),
        ("-----BEGIN RSA PRIVATE KEY-----\nMII", "Key or token"),
        ("STRICTLY CONFIDENTIAL", "Marked as confidential"),
        ("Streng vertraulich!", "Marked as confidential"),
        ("この資料は社外秘です", "Marked as confidential"),
        ("本文件为机密", "Marked as confidential"),
    ],
)
def test_what_is_found(text, kind):
    assert kinds(text) == {kind}


@pytest.mark.parametrize(
    "text",
    [
        "Below 11.5 V, check the generator. P0562, 0x7DF, C0035",
        "ESP_WheelSpeed must come every 10 ms",
        "Version 10.2.1 of the software, and 2.10.4.8",
        "The address 8.8.8.8 is public",
        "Frame 0123456789ABCDEF0 and 12345678901234567",
        "SecOC protects integrity and not confidentiality, it is non-confidential",
        "The password was wrong. Token: the unit of the AI",
        "信号的机密性",
        "Local.speed is an internal signal",
    ],
)
def test_what_is_harmless(text):
    assert not kinds(text)


def test_the_words_of_the_administrators():
    terms = [
        ("Acme", "review"),
        ("Acme Trucks", "local"),
        ("PRJ-*", "review"),
        ("北方汽车", "local"),
    ]

    def of(text):
        return {(x.text, x.mode) for x in sensitive.find(text, terms)}

    assert of("ACME_BrakeStatus is 1") == {("ACME", "review")}
    assert not of("Acmeology and PRJ")
    assert of("For acme\n trucks") == {("acme", "review"), ("acme trucks", "local")}
    assert of("Seen in prj-4711.b only") == {("prj-4711.b", "review")}
    assert of("这是北方汽车的问题") == {("北方汽车", "local")}
    assert all(x.kind == sensitive.TERM for x in sensitive.find("Acme", terms))


def test_a_secret_is_not_repeated():
    [x] = sensitive.find("password = hunter22")
    assert x.text == ""


def test_words_that_would_be_everywhere():
    assert sensitive.cleaned([" Acme  Trucks ", "acme trucks", "AB"]) == ["Acme Trucks", "AB"]
    for x in ("*", "a", " - ", "x" * 101):
        with pytest.raises(ValueError):
            sensitive.cleaned([x])


def test_long_texts_take_no_time():
    """Also those that are made to be slow. A shared document can have a million letters."""
    terms = [(f"Customer {n}*", "review") for n in range(sensitive.MOST_TERMS)]
    for text in ("The gateway forwards a frame. " * 3_000, "a" * 100_000, "a.a-" * 25_000,
                 "a@a." * 25_000, "A1" * 50_000, "\\\\a" * 30_000):  # fmt: skip
        began = time.perf_counter()
        sensitive.find(text, terms)
        assert time.perf_counter() - began < 2, text[:20]
