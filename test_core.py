import unittest
import xml.etree.ElementTree as ET
from core import HOME, auto_allowed, helper_args, quick_timer, split_mood, to_markup


class Core(unittest.TestCase):
    def test_helper_commands_run_without_asking(self):
        for c in ('artemis-do timer 600 "Pasta"', "artemis-do cancel", "artemis-do timers",
                  'artemis-do open "Firefox"', 'artemis-do find "tax 2026"'):
            self.assertTrue(auto_allowed("Bash", {"command": c}), c)

    def test_everything_else_asks(self):
        for c in ("rm -rf x", "artemis-do timer 5 a; rm x", "artemis-do open $(rm x)", "artemis-do open `id`",
                  "artemis-do cancel\nrm x", "artemis-do open a && id", "artemis-do timer 0 a", "artemis-do timer -5 a",
                  "artemis-do ring x", "artemis-do open --help", "artemis-do", "", "/tmp/artemis-do cancel",
                  "PATH=/tmp artemis-do cancel", 'artemis-do open "x', "artemis-do find a > b"):
            self.assertFalse(auto_allowed("Bash", {"command": c}), c)
        self.assertFalse(auto_allowed("Write", {"file_path": str(HOME / "a")}))
        self.assertFalse(auto_allowed("Bash", {"command": "artemis-do cancel", "run_in_background": True}))

    def test_reading(self):
        self.assertTrue(auto_allowed("Read", {"file_path": str(HOME / "Documents/a.txt")}))
        for p in (HOME / ".ssh/id_ed25519", HOME / "a/.env", "/etc/shadow", HOME / "x/../.ssh/id", HOME / "../root/a", ""):
            self.assertFalse(auto_allowed("Read", {"file_path": str(p)}), p)

    def test_helper_args(self):
        self.assertEqual(helper_args('artemis-do timer 600 "Pasta time"'), ["timer", "600", "Pasta time"])

    def test_quick_timer(self):
        for text, want in (("timer 10 min for pasta", (600, "Pasta")), ("set a timer for 1 hour", (3600, "Timer")),
                           ("Set a 5 minute timer to check the oven.", (300, "Check the oven")), ("timer 90s", (90, "Timer"))):
            self.assertEqual(quick_timer(text), want, text)
        # Anything less clear goes to Claude.
        for text in ("timer 1 hour 30 min", "timer 10 min for pasta and 5 min for eggs", "timer 0 min", "timer 10", "timer 5 months",
                     "timer 10 min for pasta then open spotify", "what is a timer", "timer at 5 pm", "timer 10 min for eggs, rice", "timer 10 min?"):
            self.assertIsNone(quick_timer(text), text)

    def test_mood(self):
        self.assertEqual(split_mood("[hmph] No."), ("hmph", "No."))
        self.assertEqual(split_mood("[wat] No."), ("happy", "No."))
        self.assertEqual(split_mood("Plain"), ("happy", "Plain"))
        self.assertEqual(split_mood("[hap"), (None, ""))
        self.assertEqual(split_mood("[NASA](https://nasa.gov)")[1], "[NASA](https://nasa.gov)")

    def test_markup_is_always_valid(self):
        self.assertEqual(to_markup("**No** <b> & `x<y`"), "<b>No</b> &lt;b&gt; &amp; <tt>x&lt;y</tt>")
        self.assertEqual(to_markup("- a\n- b"), "• a\n• b")
        self.assertIn('href="https://a.b/?x=1&amp;y=2"', to_markup("[s](https://a.b/?x=1&y=2)"))
        self.assertNotIn("<a", to_markup("[s](javascript:alert(1))"))
        ET.fromstring(f"<r>{to_markup('**a [b** c](https://x.y)')}</r>")
        full = "# T **b**\n**[s](https://a.b/**x)** `c` *i*\n```py\nif a<b: **x**\n```\n[**k**](https://e.f) \"q\" **x [y](https://z.w) t**"
        for n in range(len(full) + 1):  # every point of a streaming answer
            ET.fromstring(f"<r>{to_markup(full[:n])}</r>")


if __name__ == "__main__":
    unittest.main()
