import codecs

from django.test import TestCase

from kolibri.utils.kolibri_whitenoise.html_injection import parse_html
from kolibri.utils.kolibri_whitenoise.test.helpers import sandbox_injection


class ParseHtmlEdgeCasesTestCase(TestCase):
    def _assert_inserted_at(self, content, offset):
        self.assertEqual(
            parse_html(content),
            content[:offset] + sandbox_injection.encode() + content[offset:],
        )

    def _assert_inserted_after_first(self, content, tag):
        self._assert_inserted_at(content, content.index(tag) + len(tag))

    def _assert_inserted_after_last(self, content, tag):
        self._assert_inserted_at(content, content.rindex(tag) + len(tag))

    def test_head_in_comment_skipped(self):
        content = b"<!-- a > b <head></head> --><html><head></head><body></body></html>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_only_head_in_comment_fallback(self):
        content = b"<!-- <head></head> --><html><body></body></html>"
        self._assert_inserted_after_last(content, b"<html>")

    def test_html_in_comment_skipped(self):
        content = b"<!-- <html><head></head></html> --><html><body></body></html>"
        self._assert_inserted_after_last(content, b"<html>")

    def test_head_in_script_before_real_head(self):
        content = b'<html><script>var x = "<head>";</script><head></head></html>'
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_style_before_real_head(self):
        content = b'<html><style>.x { content: "<head>" }</style><head></head></html>'
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_malformed_tag(self):
        content = b"<html><script <head>></script><head></head></html>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_in_malformed_div_tag(self):
        content = b"<html><div <head> class='foo'><head></head></div></html>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_head_in_cdata_section(self):
        content = b"<html><![CDATA[ <head> ]]><head></head></html>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_multiple_head_tags(self):
        content = b"<html><head></head><head></head><body></body></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_with_newlines_and_whitespace(self):
        content = (
            b'<html><head \n  class="foo"\n  lang="en"\n></head><body></body></html>'
        )
        self._assert_inserted_after_first(content, b'lang="en"\n>')

    def test_mixed_case_head_tag(self):
        for tag in [b"<HEAD>", b"<Head>", b"<hEaD>", b"<heAD>"]:
            content = b"<html>" + tag + b"</head><body></body></html>"
            self._assert_inserted_after_first(content, tag)

    def test_mixed_case_html_tag(self):
        for tag in [b"<HTML>", b"<Html>", b"<hTmL>"]:
            content = tag + b"<body></body></html>"
            self._assert_inserted_after_first(content, tag)

    def test_utf8_bom_preserved(self):
        bom = b"\xef\xbb\xbf"
        content = bom + b"<!DOCTYPE html><html><head></head><body></body></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_xhtml_self_closing_head(self):
        content = b"<html><head /><body></body></html>"
        self._assert_inserted_after_first(content, b"<head />")

    def test_head_with_many_attributes(self):
        content = b'<html><head lang="en" data-foo="bar" class="main" id="head1"></head></html>'
        self._assert_inserted_after_first(content, b'id="head1">')

    def test_bare_body_content(self):
        self._assert_inserted_at(b"<body><p>Hello world</p></body>", 0)

    def test_just_text_content(self):
        self._assert_inserted_at(b"Hello, this is just plain text", 0)

    def test_html_with_xml_declaration(self):
        content = b'<?xml version="1.0"?><!DOCTYPE html><html><head></head><body></body></html>'
        self._assert_inserted_after_first(content, b"<head>")

    def test_frameset_html(self):
        content = b"<html><head><title>Frames</title></head><frameset><frame src='a.html'></frameset></html>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_immediately_after_doctype(self):
        content = b"<!DOCTYPE html><head></head><body></body>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_comment_and_doctype_without_head(self):
        content = b"\n<!-- c -->\n<!DOCTYPE html>\n<p>x</p>"
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_utf8_bom_without_head(self):
        bom = b"\xef\xbb\xbf"
        self._assert_inserted_at(bom + b"<p>x</p>", len(bom))

    def test_utf8_bom_and_doctype_without_head(self):
        content = b"\xef\xbb\xbf<!DOCTYPE html><p>x</p>"
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_xml_declaration_and_doctype_without_head(self):
        content = b'<?xml version="1.0"?><!DOCTYPE html><p>x</p>'
        self._assert_inserted_after_first(content, b"<!DOCTYPE html>")

    def test_head_in_title_skipped(self):
        content = b"<html><title><head></title><head>"
        self._assert_inserted_after_last(content, b"<head>")

    def test_head_after_body_content_ignored(self):
        self._assert_inserted_at(b"<body><p></p><head></head>", 0)

    def test_comment_closed_by_bang(self):
        content = b"<html><!-- x --!><head>"
        self._assert_inserted_after_last(content, b"<head>")

    def _padded_to(self, prefix, meta, end, open_tag=b"<title>", close_tag=b"</title>"):
        filler = end - len(prefix) - len(open_tag) - len(close_tag) - len(meta)
        content = prefix + open_tag + b"x" * filler + close_tag + meta
        self.assertEqual(len(content), end)
        return content

    def test_head_charset_meta_near_prescan_limit(self):
        content = self._padded_to(b"<html><head>", b'<meta charset="utf-8">', 1000)
        self._assert_inserted_at(content, 1000)

    def test_body_charset_meta_pushed_past_prescan_limit(self):
        content = self._padded_to(
            b"<html><head></head><body>", b"<meta charset=utf-8>", 1024, b"<p>", b"</p>"
        )
        self._assert_inserted_at(content, 1024)

    def test_body_charset_meta_left_within_prescan_limit(self):
        content = self._padded_to(
            b"<html><head></head><body>",
            b"<meta charset=utf-8>",
            1024 - len(sandbox_injection),
            b"<p>",
            b"</p>",
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_head_charset_meta_after_noscript(self):
        content = self._padded_to(
            b"<html><head><noscript><img></noscript>", b"<meta charset=utf-8>", 1200
        )
        self._assert_inserted_at(content, 1200)

    def test_head_http_equiv_meta_past_prescan_limit(self):
        content = self._padded_to(
            b"<html><head>",
            b'<META HTTP-EQUIV="Content-Type" content="text/html; charset=utf-8">',
            1200,
        )
        self._assert_inserted_at(content, 1200)

    def test_body_charset_meta_past_prescan_limit_ignored(self):
        content = self._padded_to(
            b"<html><head></head><body>", b"<meta charset=utf-8>", 1100, b"<p>", b""
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_body_charset_meta_starting_before_prescan_limit(self):
        meta = b"<meta charset=windows-1251>"
        for start in (1000, 1023):
            content = self._padded_to(
                b"<html><head></head><body>", meta, start + len(meta), b"<p>", b""
            )
            self._assert_inserted_after_first(content, meta)

    def test_body_charset_meta_starting_at_prescan_limit_ignored(self):
        meta = b"<meta charset=windows-1251>"
        content = self._padded_to(
            b"<html><head></head><body>", meta, 1024 + len(meta), b"<p>", b""
        )
        self._assert_inserted_after_first(content, b"<head>")

    def test_long_body_charset_meta_ending_near_prescan_limit(self):
        meta = b'<meta charset=utf-8 content="' + b"x" * 200 + b'">'
        content = self._padded_to(
            b"<html><head></head><body>", meta, 1000, b"<p>", b"</p>"
        )
        self._assert_inserted_after_first(content, meta)

    def test_head_charset_meta_after_other_head_start_tags(self):
        content = b"<html><head><link href=a.css><base href=/><template></template><basefont><bgsound><noframes></noframes><meta charset=utf-8><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=utf-8>")

    def test_bogus_end_tag_comment_keeps_head_region(self):
        content = b"<!DOCTYPE html><html></ x><head class='a>b'><title>t</title>"
        self._assert_inserted_after_first(content, b"<head class='a>b'>")

    def test_charset_meta_in_comment_ignored(self):
        content = b"<html><head><!-- a > <meta charset=utf-8> --><title>t</title>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_charset_in_other_attribute_value_ignored(self):
        content = b'<html><head><meta name=description content="charset=utf-8"><meta charset=utf-8>'
        self._assert_inserted_after_last(content, b"<meta charset=utf-8>")

    def test_charset_meta_with_bracket_in_quoted_value(self):
        content = b'<html><head><meta content="a>b" charset=utf-8><title>t</title>'
        self._assert_inserted_after_first(content, b"charset=utf-8>")

    def test_charset_meta_after_comment_opener_in_script(self):
        content = b'<html><head><script>x="<!--</div>"</script><meta charset=utf-8>'
        self._assert_inserted_after_first(content, b"<meta charset=utf-8>")

    def test_charset_meta_after_quote_in_unquoted_value(self):
        content = b"<html><head><meta name=x content=it's><meta charset=windows-1251><title>a</title><script>v='1'</script>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def test_content_type_meta_without_charset_ignored(self):
        content = b"<html><head><meta http-equiv=Content-Type content=text/html><meta charset=windows-1251><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def test_content_type_meta_with_spaces_around_equals(self):
        content = self._padded_to(
            b"<html><head></head><body>",
            b'<meta http-equiv=Content-Type content="text/html; charset = windows-1251">',
            1000,
            b"<p>",
            b"</p>",
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_empty_charset_meta(self):
        content = self._padded_to(
            b'<html><head><meta charset="">', b"<meta charset=windows-1251>", 1000
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_unknown_label_meta(self):
        content = self._padded_to(
            b'<html><head><meta charset="utf8mb4">',
            b"<meta charset=windows-1251>",
            1000,
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_with_label_python_lacks_near_prescan_limit(self):
        content = self._padded_to(
            b"<html><head>", b'<meta charset="windows-874">', 1000
        )
        self._assert_inserted_at(content, 1000)

    def test_charset_meta_after_non_encoding_label_meta(self):
        content = self._padded_to(
            b"<html><head><meta charset=rot13>", b"<meta charset=utf-8>", 967
        )
        self._assert_inserted_at(content, 967)

    def test_content_type_meta_first_duplicate_attribute_wins(self):
        content = b'<html><head><meta http-equiv=Content-Type http-equiv=refresh content="charset=utf-8"><title>t</title>'
        self._assert_inserted_after_first(content, b'charset=utf-8">')

    def test_empty_comment_closes_at_once(self):
        content = b"<html><!--><head><title>t</title>"
        self._assert_inserted_after_first(content, b"<head>")

    def test_br_end_tag_ends_head_region(self):
        content = b"<html></br><head><title>t</title>"
        self._assert_inserted_after_first(content, b"<html>")

    def test_charset_meta_after_doctype_without_head(self):
        content = b"<!DOCTYPE html><meta charset=windows-1251><title>t</title>"
        self._assert_inserted_after_first(content, b"<meta charset=windows-1251>")

    def _assert_utf16_inserted_after(self, codec, page, tag):
        page = "\ufeff" + page
        offset = page.index(tag) + len(tag)
        self.assertEqual(
            parse_html(page.encode(codec)),
            (page[:offset] + sandbox_injection + page[offset:]).encode(codec),
        )

    def test_utf16le_page_gets_utf16le_script_after_head(self):
        self._assert_utf16_inserted_after(
            "utf-16-le",
            "<!DOCTYPE html><html><head><title>Привет</title></head><body>Мир</body></html>",
            "<head>",
        )

    def test_utf16be_page_without_head_gets_script_after_doctype(self):
        self._assert_utf16_inserted_after(
            "utf-16-be",
            "<!DOCTYPE html><p>Привет</p>",
            "<!DOCTYPE html>",
        )

    def test_utf16_page_with_non_bmp_character_before_head(self):
        self._assert_utf16_inserted_after(
            "utf-16-le",
            "<!-- 😀 --><html><head><title>t</title></head>",
            "<head>",
        )

    def test_utf16_page_with_odd_byte_count_keeps_trailing_byte(self):
        page = codecs.BOM_UTF16_LE + "<html><head>".encode("utf-16-le")
        self.assertEqual(
            parse_html(page + b"x"),
            page + sandbox_injection.encode("utf-16-le") + b"x",
        )
