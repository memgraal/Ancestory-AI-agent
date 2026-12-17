import unittest


class AbbreviationTest(unittest.TestCase):
    def test_chas_matches_charles(self):
        from ancestory.archive import Archive, ArchivePage
        archive = Archive([
            ArchivePage(id="a-other", document="d", title="t", locator="l",
                        text="Apr. 22, Amherst: Martha L. Wetherbee, at home, Haverhill"),
            ArchivePage(id="m", document="d", title="t", locator="l",
                        text="Apr. 5, Amherst: Chas. H. Wetherbee, farmer"),
        ])
        self.assertEqual("m", archive.search("Charles H. Wetherbee")[0].id)


if __name__ == "__main__":
    unittest.main()
