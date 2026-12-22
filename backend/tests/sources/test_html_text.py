"""Tests for sources/html_text.py."""

from __future__ import annotations

from jobhunter.sources.html_text import html_to_text, main_text


def test_blocks_become_lines_and_list_items_get_bullets() -> None:
    html = "<h2>About</h2><p>Build   things\nwell.</p><ul><li>SQL</li><li>Python</li></ul>"
    assert html_to_text(html, 1000) == "About\nBuild things well.\n• SQL\n• Python"


def test_page_furniture_and_comments_are_dropped() -> None:
    html = (
        "<html><head><title>T</title><style>p{}</style></head><body>"
        "<header>Menu</header><nav>Home</nav><!-- hidden --><script>x()</script>"
        "<p>Real text</p><form>Search</form><footer>Bye</footer></body></html>"
    )
    assert html_to_text(html, 1000) == "Real text"


def test_entities_are_decoded_and_br_breaks_lines() -> None:
    assert html_to_text("<p>Tom &amp; Jerry<br>next&nbsp;line</p>", 100) == "Tom & Jerry\nnext line"


def test_empty_bullet_and_blank_input() -> None:
    assert html_to_text("<ul><li></li><li>One</li></ul>", 100) == "• One"
    assert html_to_text("   ", 100) == ""
    assert main_text("", 100) == ""


def test_cut_to_max_chars() -> None:
    text = html_to_text("<p>" + "word " * 100 + "</p>", 20)
    assert len(text) <= 20
    assert not text.endswith(" ")
    assert html_to_text("<p>abc</p>", 0) == ""


def test_main_text_prefers_main_then_article_then_body() -> None:
    page = "<body><nav>Menu</nav><p>Outside</p><main><p>Inside main</p></main></body>"
    assert main_text(page, 100) == "Inside main"
    assert main_text("<body><p>Out</p><article><p>In article</p></article></body>", 100) == (
        "In article"
    )
    assert main_text("<body><nav>x</nav><p>Only body</p></body>", 100) == "Only body"


# ------------------------------------------- text cleaned once at the door (ADR-012 point 8)


def test_a_lone_surrogate_is_removed_not_a_crash() -> None:
    """QC B3-b: lxml raised UnicodeEncodeError on a lone surrogate, so the page failed."""
    html = "<p>Own the \ud83d warehouse</p><ul><li>SQL\udfff</li></ul>"
    assert html_to_text(html, 1000) == "Own the warehouse\n• SQL"
    assert main_text(f"<main>{html}</main>", 1000) == "Own the warehouse\n• SQL"


def test_control_characters_are_removed_and_white_space_still_separates_words() -> None:
    html = "<p>Build\x00 data\x1b pipelines\nwith\tPython\x0bdaily\x85now.</p>"
    assert html_to_text(html, 1000) == "Build data pipelines with Python daily now."


def test_text_split_by_a_tag_is_nfc_normalised() -> None:
    assert html_to_text("<p>Montre<b>́</b>al</p>", 100) == "Montréal"


def test_real_text_is_kept_as_it_is() -> None:
    html = "<h2>À propos</h2><p>Équipe données – Bengaluru 🚀</p><li>डेटा</li>"
    assert html_to_text(html, 1000) == "À propos\nÉquipe données – Bengaluru 🚀\n• डेटा"
