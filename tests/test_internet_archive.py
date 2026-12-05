import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from ancestory.internet_archive import ArchiveUnavailable, InternetArchive, parse_ocr
from ancestory.web import create_app


_OCR = """
<DjVuXML><BODY>
<OBJECT><HIDDENTEXT><LINE><WORD>Секретарь</WORD><WORD>Новгородскаго</WORD>
<WORD>губернскаго</WORD><WORD>статистическаго</WORD>
<WORD>комитета</WORD><WORD>Минцловъ</WORD></LINE></HIDDENTEXT></OBJECT>
<OBJECT><HIDDENTEXT><LINE><WORD>Нерелевантный</WORD><WORD>фрагмент</WORD>
<WORD>справочника</WORD><WORD>за</WORD><WORD>другой</WORD><WORD>годъ</WORD></LINE></HIDDENTEXT></OBJECT>
</BODY></DjVuXML>
""".encode()


class InternetArchiveTest(unittest.TestCase):
    def test_lazy_load_once_and_keep_original_spelling(self):
        source = InternetArchive()
        with patch("ancestory.internet_archive.download_ocr", return_value=_OCR) as fetch:
            self.assertEqual([], source.search(" "))
            fetch.assert_not_called()
            result = source.search("Минцлов")
            self.assertEqual(result, source.search("Минцловъ"))
            fetch.assert_called_once_with()
        self.assertEqual(1, len(result))
        page = result[0]
        self.assertEqual("reference", page.kind)
        self.assertIn("Минцловъ", page.text)
        self.assertTrue(page.url.endswith("/page/n0/mode/1up"))

    def test_invalid_or_empty_ocr_is_an_error_not_an_empty_search(self):
        for data in (b"not XML", b"<DjVuXML><BODY/></DjVuXML>", b"<!ENTITY example 'x'>"):
            with self.subTest(data=data), self.assertRaises(ArchiveUnavailable):
                parse_ocr(data)

    def test_title_page_matches_editor_surname_in_nominative(self):
        body = _OCR.split(b"<BODY>")[1].split(b"</BODY>")[0]
        data = b"<DjVuXML><BODY>" + b"<OBJECT/>" * 4 + body + b"</BODY></DjVuXML>"
        archive = parse_ocr(data)
        first = archive.search("Минцлов Новгородская губерния 1912", limit=1)[0]
        self.assertEqual("ia-novgorod-1912-n5-1", first.id)
        self.assertNotIn("search_aliases", first.model_dump())
        self.assertIn("Минцлова", first.text)

    def test_web_status_does_not_download_source(self):
        with patch("ancestory.internet_archive.download_ocr") as fetch:
            client = TestClient(create_app(internet_archive=True), base_url="http://localhost")
            response = client.get("/api/status")
            fetch.assert_not_called()
        self.assertEqual("archive", response.json()["mode"])
        self.assertTrue(response.json()["suggestions"])
