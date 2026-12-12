from symrelay.media import shrink
from symrelay.render import (Resolvers, emoji_choices, emoji_view, emojize, forwarded_html, poll_view,
                             sticker_view, to_html, to_text)

R = Resolvers(user=lambda i: {1: "Aino"}.get(i), role=lambda i: "mods", channel=lambda i: "general")


def test_text_resolves_mentions_and_emoji():
    assert to_text("hi <@1> in <#5> <:pog:123> \U0001f44d", R) == "hi @Aino in #general :pog: :thumbs_up:"
    assert to_text("<@!99>", R) == "@unknown"


def test_html_escapes_untrusted_input():
    out = to_html("<script>alert(1)</script> & <b>x</b>", R)
    assert "<script>" not in out and "&lt;script&gt;" in out and "&amp;" in out
    assert "<b>x</b>" not in out


def test_html_nul_bytes_cannot_forge_a_stash_placeholder():
    # \x00<index>\x00 is the stash marker; a NUL in the message must be stripped, not
    # read back as a placeholder (which would inject another fragment or crash).
    out = to_html("a\x00999\x00b <@1>", R)
    assert "\x00" not in out and "a999b" in out and "@Aino" in out
    assert to_html("\x00", R) == ""


def test_emojize_preserves_custom_markup_next_to_shortcodes():
    assert emojize(":thumbs_up:<:thumbs_up:123><a:thumbs_up:456>:thumbs_up:") == (
        "👍<:thumbs_up:123><a:thumbs_up:456>👍"
    )


def test_html_markdown_subset():
    out = to_html("**bold** *it* __u__ `co*de*` ||sp|| ~~gone~~", R)
    assert "<b>bold</b>" in out and "<i>it</i>" in out and "<u>u</u>" in out
    assert "co*de*" in out  # markdown not applied inside code
    assert "[spoiler]" in out and "sp" not in out.replace("[spoiler]", "")


def test_html_mentions_and_newlines():
    out = to_html("hey <@1>\nline2 @everyone", R)
    assert '<font color="#c9cdfb"><b>@Aino</b></font>' in out
    assert "<br>" in out and "<b>@everyone</b>" in out


def test_snake_case_words_are_not_italicised():
    assert "<i>" not in to_html("my_var_name and file_name.py", R)


def test_shrink_circle_and_thumb():
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (500, 300), (255, 0, 0, 128)).save(buf, "PNG")
    out = Image.open(io.BytesIO(shrink(buf.getvalue(), 40, True)))
    assert out.size == (40, 40) and out.format == "JPEG"
    out = Image.open(io.BytesIO(shrink(buf.getvalue(), 120, False)))
    assert out.size == (120, 72)


def test_gif_mapping_matches_tenor_giphy_and_discord():
    from symrelay.render import gif_url, message_gif

    assert gif_url("https://media.tenor.com/k0X2Lc8gU6EAAAPo/cat-jam.mp4") == \
        "https://media.tenor.com/k0X2Lc8gU6EAAAAM/cat-jam.gif"
    assert gif_url("https://media1.giphy.com/media/v1.Y2lk/abc123/giphy.mp4") == \
        "https://media.giphy.com/media/abc123/200w.gif"
    assert gif_url("https://cdn.discordapp.com/attachments/1/2/a.gif") == "https://cdn.discordapp.com/attachments/1/2/a.gif"
    assert gif_url("https://cdn.discordapp.com/attachments/1/2/a.png") is None
    assert gif_url("https://example.com/x.gif") is None
    g = message_gif([], [{"type": "gifv", "url": "https://tenor.com/view/x-1",
                          "thumbnail": {"url": "https://media.tenor.com/abcdefghijkAAAAe/x.png", "width": 4, "height": 3},
                          "video": {"url": "https://media.tenor.com/abcdefghijkAAAPo/x.mp4"}}])
    assert g["src"].startswith("/gif?s=200&u=https%3A%2F%2Fmedia.tenor.com%2FabcdefghijkAAAAM%2Fx.gif")
    assert g["thumb"].startswith("/media?s=240&u=") and (g["w"], g["h"]) == (4, 3)
    big = [{"filename": "a.gif", "content_type": "image/gif", "size": 50_000_000, "url": "https://cdn.discordapp.com/a.gif"}]
    assert message_gif(big, []) is None
    assert message_gif([], [{"type": "rich", "title": "t"}]) is None


def test_shrink_gif_keeps_animation_and_limits_size():
    import io

    from PIL import Image

    from symrelay.media import shrink_gif

    frames = [Image.new("RGB", (480, 270), (i * 20, 0, 255 - i * 20)) for i in range(12)]
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=80, loop=0)
    out = shrink_gif(buf.getvalue(), 200)
    with Image.open(io.BytesIO(out)) as im:
        assert im.format == "GIF" and im.size == (200, 112) and im.n_frames == 12
    try:
        shrink_gif(b"\x89PNG not a gif", 200)
    except Exception:
        pass
    else:
        raise AssertionError("non-GIF accepted")


def test_forwarded_html():
    assert forwarded_html("hi") == '<font color="#949ba4"><i>Forwarded</i></font><br>hi'
    assert forwarded_html("") == '<font color="#949ba4"><i>Forwarded</i></font>'


def test_emoji_choices_sorts_and_filters_before_capping():
    raw = [{"name": f"emoji_{i:03}", "id": i + 1} for i in reversed(range(501))]
    raw.extend([
        {"name": "A" * 32, "id": "1" * 20, "animated": True},
        {"name": "A" * 33, "id": "1"},
        {"name": "another", "id": "1" * 21},
        {"name": "disabled", "id": "2", "available": False},
    ])

    choices = emoji_choices(raw)

    assert choices == (
        [{"key": "A" * 32 + ":" + "1" * 20, "label": ":" + "A" * 32 + ":", "animated": True}]
        + [{"key": f"emoji_{i:03}:{i + 1}", "label": f":emoji_{i:03}:", "animated": False} for i in range(499)]
    )


def test_html_headers_lists_and_subtext():
    out = to_html("# Big\n## Mid\n### Small\n1. one\n2) two\n- a\n* b\n-# subtext note", R)
    assert "<b>Big</b>" in out and "<b>Mid</b>" in out and "<b>Small</b>" in out
    assert "1. one" in out and "2) two" in out          # ordered numbers kept as written
    assert "• a" in out and "• b" in out                # unordered bullets
    assert '<font color="#949ba4">subtext note</font>' in out


def test_poll_view_reads_question_answers_and_counts():
    poll = {
        "question": {"text": "Which build?"},
        "answers": [{"answer_id": 1, "poll_media": {"text": "Belle"}},
                    {"answer_id": 2, "poll_media": {"text": "Anna"}}],
        "expiry": "2030-01-01T00:00:00+00:00",
        "allow_multiselect": True,
        "results": {"answer_counts": [{"id": 1, "count": 3, "me_voted": True},
                                      {"id": 2, "count": 1, "me_voted": False}]},
    }
    v = poll_view(poll, R)
    assert v["question"] == "Which build?"
    assert v["answers"] == [{"text": "Belle", "n": 3, "me": True},
                            {"text": "Anna", "n": 1, "me": False}]
    assert v["ends"] == "2030-01-01T00:00:00+00:00" and v["multi"] is True
    assert poll_view(None, R) is None
    assert poll_view({"question": {}, "answers": []}, R) is None


def test_sticker_view_thumbs_png_and_name_only_lottie():
    v = sticker_view([{"id": "123", "name": "happy", "format_type": 1},
                      {"id": "456", "name": "lottie", "format_type": 3},
                      {"id": "789", "name": "gif", "format_type": 4},
                      {"id": "abc", "name": "bad"},          # non-numeric id dropped
                      {"id": "999", "name": "fourth"}])      # capped at 3
    assert [s["name"] for s in v] == ["happy", "lottie", "gif"]
    assert v[0]["thumb"].startswith("/media?s=160&u=https%3A%2F%2Fcdn.discordapp.com%2Fstickers%2F123.png")
    assert v[1]["thumb"] is None                              # Lottie has no still
    assert sticker_view(None) == []


def test_emoji_view_static_png_per_unique_id_and_capped():
    v = emoji_view("hi <:symbian:940000000000000001> <a:spin:940000000000000002> again <:symbian:940000000000000001>")
    assert [e["name"] for e in v] == ["symbian", "spin"]           # duplicates dropped
    assert v[0]["id"] == "940000000000000001"
    # always the static PNG, even for animated (a_) emoji; rides the allow-listed /media proxy
    assert v[1]["img"] == ("/media?s=32&u=https%3A%2F%2Fcdn.discordapp.com%2Femojis%2F940000000000000002.png")
    assert emoji_view("") == [] and emoji_view(None) == []
    many = " ".join(f"<:e{i}:{1000000000000000000 + i}>" for i in range(20))
    assert len(emoji_view(many)) == 8                              # MAX_MSG_EMOJIS
    assert emoji_view("<:bad name:123> <:x:notanumber>") == []      # malformed ids dropped
