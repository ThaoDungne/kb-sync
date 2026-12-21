from scraper import build_articles, html_to_markdown, save_articles, slugify


def raw(id, title, body="<p>Hi</p>"):
    return {"id": id, "title": title, "html_url": f"https://x.test/{id}", "body": body}


def test_headings_lose_bold_and_h1_is_demoted():
    assert html_to_markdown("<h1><strong>Setup</strong></h1><h3></h3>") == "## Setup"


def test_split_and_nested_bold_is_merged():
    md = html_to_markdown("<p><strong>me</strong><strong><b>nu</b></strong> x</p>")
    assert md == "**menu** x"


def test_blank_bold_keeps_the_space_between_words():
    assert html_to_markdown("<p>through<strong> </strong>here</p>") == "through here"


def test_links_are_kept_as_written():
    md = html_to_markdown('<p><a href="/hc/en-us/articles/1">A</a> <a href="#x">B</a></p>')
    assert md == "[A](/hc/en-us/articles/1) [B](#x)"


def test_only_linked_anchors_are_kept():
    md = html_to_markdown(
        '<a href="#one">Go</a><p><a name="one"></a></p><h2 id="unused">One</h2>'
    )
    assert '<a id="one"></a>' in md
    assert "unused" not in md


def test_code_block_whitespace_is_preserved():
    md = html_to_markdown("<pre><code>a:\n  b: 1\n\n\n\nc: 2</code></pre>")
    assert md == "```\na:\n  b: 1\n\n\n\nc: 2\n```"


def test_br_in_code_block_is_a_plain_newline():
    assert html_to_markdown("<pre>a<br>b_c</pre>") == "```\na\nb_c\n```"


def test_images_in_tables_and_headings_are_kept():
    md = html_to_markdown(
        '<h2>T<img src="/1.png"></h2><table><tr><td>A</td><td><p><img src="/2.png"></p></td></tr></table>'
    )
    assert "/1.png" in md and "/2.png" in md


def test_one_column_table_becomes_blockquote():
    md = html_to_markdown("<table><tr><td>NOTE</td></tr><tr><td>Read me</td></tr></table>")
    assert md == "> NOTE\n>\n> Read me"


def test_data_table_stays_a_table():
    md = html_to_markdown(
        "<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></table>"
    )
    assert md == "| A | B |\n| --- | --- |\n| 1 | 2 |"


def test_video_embed_becomes_link():
    md = html_to_markdown('<iframe src="//youtube.com/embed/1"></iframe>')
    assert md == "[Video](https://youtube.com/embed/1)"


def test_slugify():
    assert slugify("What's New? Café & TV ") == "whats-new-cafe-tv"


def test_article_has_title_and_url_and_unique_filename():
    first, second = build_articles([raw(1, "Same"), raw(2, "Same")])
    assert first.markdown == "# Same\n\nArticle URL: https://x.test/1\n\nHi\n"
    assert (first.filename, second.filename) == ("same-1.md", "same-2.md")


def test_save_removes_stale_files(tmp_path):
    (tmp_path / "old.md").write_text("old")
    save_articles(build_articles([raw(1, "New")]), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["new.md"]
