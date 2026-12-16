import macos


class ListedDriver(macos.Driver):
    def __init__(self, listed):
        self.listed = listed

    def run(self, *args):
        assert args == ("list",)
        return "\n".join(f"{source_id}\t{name}" for source_id, name in self.listed)


def test_layouts_keep_abc_and_named_layouts_without_excluded_scripts():
    driver = ListedDriver(
        [
            ("com.apple.keylayout.ABC", "ABC"),
            ("com.apple.keylayout.US", "U.S."),
            ("com.apple.keylayout.Persian-ISIRI2901", "Persian - Standard"),
            ("com.apple.keylayout.Afghan-Dari", "Afghan Dari"),
            ("com.apple.keylayout.Pashto", "Pashto"),
            ("com.apple.keylayout.Urdu", "Urdu"),
            ("com.apple.keylayout.Arabic", "Arabic"),
            ("com.apple.keylayout.Greek", "Greek"),
            ("com.apple.keylayout.Syriac-Arabic", "Syriac - Arabic"),
            ("com.apple.keylayout.Mandaic-Arabic", "Mandaic - Arabic"),
        ]
    )

    assert driver.layouts() == [
        ("ABC", "com.apple.keylayout.ABC"),
        ("Persian - Standard", "com.apple.keylayout.Persian-ISIRI2901"),
        ("Afghan Dari", "com.apple.keylayout.Afghan-Dari"),
        ("Pashto", "com.apple.keylayout.Pashto"),
        ("Urdu", "com.apple.keylayout.Urdu"),
        ("Arabic", "com.apple.keylayout.Arabic"),
        ("Greek", "com.apple.keylayout.Greek"),
    ]
