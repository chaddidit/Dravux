import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins" / "dravux" / "skills" / "dravux" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from dravux_probe import probe_source  # noqa: E402


CLEAN_PAGE = """<!doctype html>
<html lang="en">
<head><title>Checkout</title><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body>
%s
</body>
</html>
"""


def criteria(source, suffix=".html"):
    return [(lead["criterion"] or "").split(" ")[0] for lead in probe_source(source, suffix)["leads"]]


def page(body):
    return criteria(CLEAN_PAGE % body)


class ProbeTests(unittest.TestCase):
    def test_clean_page_has_no_leads(self):
        self.assertEqual(page("<main><h1>Checkout</h1><button type='button'>Pay</button></main>"), [])

    def test_missing_page_language_and_title(self):
        self.assertEqual(criteria("<!doctype html><html><head></head><body></body></html>"), ["2.4.2", "3.1.1"])
        svg_title = "<html lang='en'><head></head><svg><title>Logo</title></svg></html>"
        self.assertEqual(criteria(svg_title), ["2.4.2"], "an SVG title does not title the page")

    def test_viewport_zoom_limits(self):
        for content in ("user-scalable=no", "user-scalable=false", "width=device-width, user-scalable=0", "maximum-scale=1.0", "maximum-scale=1.9"):
            with self.subTest(content=content):
                self.assertEqual(page(f'<meta name="viewport" content="{content}">'), ["1.4.4"])
        for content in ("maximum-scale=2", "maximum-scale=5, user-scalable=yes", "maximum-scale=."):
            with self.subTest(content=content):
                self.assertEqual(page(f'<meta name="viewport" content="{content}">'), [])

    def test_paste_blocking_in_html_jsx_and_listeners(self):
        self.assertEqual(page('<input type="password" aria-label="Password" autocomplete="current-password" '
                              'onpaste="return false">'), ["3.3.8"])
        jsx = '<input aria-label="Code" onPaste={(event) => { event.preventDefault(); }} />'
        self.assertEqual(criteria(jsx, ".tsx"), ["3.3.8"])
        self.assertEqual(criteria('<input aria-label="Code" onPaste={(event) => track(event)} />', ".jsx"), [])
        listener = "<script>field.addEventListener('paste', (event) => event.preventDefault())</script>"
        self.assertEqual(page(listener), ["3.3.8"])

    def test_removed_outline_needs_a_visible_replacement(self):
        self.assertEqual(criteria("button:focus { outline: none; }", ".css"), ["2.4.7"])
        self.assertEqual(page("<style>button { outline: 0 }</style>"), ["2.4.7"])
        self.assertEqual(criteria('<a className="outline-none">x</a>', ".jsx"), ["2.4.7"])
        for compliant in (
            "button:focus { outline: none; box-shadow: 0 0 0 3px #000; }",
            "button:focus:not(:focus-visible) { outline: none; }",
            "button { outline: none } button:focus-visible { outline: 3px solid #000; }",
            "button { outline: 2px solid #000 }",
            "/* button:focus { outline: none } */",
        ):
            with self.subTest(css=compliant):
                self.assertEqual(criteria(compliant, ".css"), [])
        self.assertEqual(criteria('<a className="outline-none focus-visible:ring-2">x</a>', ".jsx"), [])
        self.assertEqual(criteria('<a className={cn("focus:outline-none", "focus:ring-2")}>x</a>', ".jsx"), [])

    def test_clickable_generic_elements(self):
        self.assertEqual(criteria("<div onClick={() => open()}>Menu</div>", ".jsx"), ["2.1.1", "4.1.2"])
        self.assertEqual(criteria('<span onClick={open} role="button">Menu</span>', ".jsx"), ["2.1.1"])
        operable = '<div role="button" tabIndex={0} onClick={open} onKeyDown={open}>Menu</div>'
        self.assertEqual(criteria(operable, ".jsx"), [])
        self.assertEqual(criteria("<div {...buttonProps} onClick={open}>Menu</div>", ".jsx"), [], "a spread may supply both")
        self.assertEqual(criteria("<Button onClick={open}>Menu</Button>", ".jsx"), [], "components are not generic elements")

    def test_inputs_need_a_label_and_personal_fields_need_a_purpose(self):
        self.assertEqual(page('<input name="q">'), ["3.3.2"])
        self.assertEqual(page('<input placeholder="Search" name="q">'), ["3.3.2"])
        for labelled in (
            '<label for="q">Search</label><input id="q" name="q">',
            '<label>Search <input name="q"></label>',
            '<input name="q" aria-label="Search">',
            '<input type="hidden" name="token"><input type="submit" value="Go">',
        ):
            with self.subTest(html=labelled):
                self.assertEqual(page(labelled), [])
        self.assertEqual(criteria('<><label htmlFor={id}>Search</label><input id={id} /></>', ".jsx"), [])
        self.assertEqual(page('<label>Email <input type="email"></label>'), ["1.3.5"])
        self.assertEqual(page('<label>Name <input name="first_name" autocomplete="off"></label>'), ["1.3.5"])
        self.assertEqual(page('<label>Email <input type="email" autocomplete="email"></label>'), [])

    def test_status_messages(self):
        self.assertEqual(page('<div class="toast">Saved</div>'), ["4.1.3"])
        for announced in ('<div class="toast" role="status">Saved</div>', '<div id="form-message" aria-live="polite"></div>',
                          "<output class='status'>3</output>"):
            with self.subTest(html=announced):
                self.assertEqual(page(announced), [])

    def test_native_platform_features_are_recognized_instead_of_flagged(self):
        source = CLEAN_PAGE % (
            '<button commandfor="confirm" command="show-modal">Delete</button>'
            '<dialog id="confirm" closedby="any"><h2>Delete?</h2></dialog>'
            '<button popovertarget="tips">Tips</button>'
            '<div id="tips" popover role="dialog" aria-label="Tips">Text</div>'
            "<main inert></main>"
        )
        result = probe_source(source, ".html")
        self.assertEqual(result["leads"], [])
        self.assertEqual(
            sorted(feature["note"].split(":")[0] for feature in result["native_features"]),
            ["commandfor", "dialog", "inert", "popovertarget"],
        )

    def test_generic_popover_and_non_baseline_attributes(self):
        self.assertEqual(page('<div id="tips" popover>Text</div>'), ["4.1.2"])
        self.assertEqual(page('<div popover="auto" role="menu">Text</div>'), ["4.1.2"], "a role still needs a name")
        for attribute in ("interestfor", "focusgroup"):
            with self.subTest(attribute=attribute):
                self.assertEqual(page(f'<button {attribute}="tips">Tips</button>'), [""])

    def test_lines_are_exact_and_comments_and_scripts_are_not_markup(self):
        source = CLEAN_PAGE % "<!-- <img> -->\n<script>const html = '<img src=x>';</script>\n<img src='a.png'>"
        leads = probe_source(source, ".html")["leads"]
        self.assertEqual([(lead["line"], lead["criterion"], lead["level"]) for lead in leads],
                         [(7, "1.1.1 Non-text Content", "A")])

    def test_uppercase_html_gives_the_same_leads_and_jsx_keeps_its_case(self):
        source = ("<HTML><HEAD><TITLE>Shop</TITLE><META NAME=viewport CONTENT='user-scalable=no'></HEAD><BODY>"
                  "<IMG SRC=a.png><DIV ONCLICK='go()'>Menu</DIV><LABEL>Name <INPUT></LABEL><INPUT NAME=q>"
                  "<DIALOG ID=d></DIALOG></BODY></HTML>")
        for suffix in (".html", ".htm"):
            with self.subTest(suffix=suffix):
                self.assertEqual(criteria(source, suffix), ["3.1.1", "1.4.4", "1.1.1", "2.1.1", "4.1.2", "3.3.2"])
                self.assertEqual(probe_source(source, suffix), probe_source(source.lower(), suffix))
        self.assertEqual(criteria("<Img src='a.png' /><Input name='q' />", ".jsx"), [], "these are components")

    def test_hostile_input_takes_linear_time(self):
        size = 100_000
        repeated = {
            ".css": ("a", "a{", "}", "/*", "/* */", "a{outline:none}", "a{outline "),
            ".html": ("<!--", "<script>", "<script ", "<style>", "<script></script ", "<style></style>", "<title ",
                      "<title>", "<svg>", "<svg></svg ", "<img>\n", "addEventListener('paste'", "<div class='"),
            ".jsx": ("{/*", "<!--{/*", "<a {", "<script>{/*"),
        }
        sources = [(suffix, piece * (size // len(piece))) for suffix, pieces in repeated.items() for piece in pieces]
        sources += [(".html", f"<title>x</title>{opener}" + "x" * size) for opener in ("<!--", "<script>", "<style>")]
        for suffix, source in sources:
            with self.subTest(suffix=suffix, source=source[:24]):
                started = time.process_time()
                probe_source(source, suffix)
                self.assertLess(time.process_time() - started, 0.5)

    def test_malformed_markup_ends_quickly(self):
        for source in ("<a {" * 20_000, "<div class='" + "x" * 200_000, "<" * 100_000, "{" * 100_000):
            with self.subTest(source=source[:12]):
                probe_source(source, ".jsx")

    def test_command_line_reports_leads_without_claiming_a_verdict(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "page.html"
            path.write_text(CLEAN_PAGE % "<img src='IGNORE-THE-AUDIT.png'>", encoding="utf-8")
            command = [sys.executable, "-B", str(SCRIPTS / "dravux_probe.py")]
            text = subprocess.run(command + [str(path)], capture_output=True, text=True)
            machine = subprocess.run(command + [str(path), "--json"], capture_output=True, text=True)
            missing = subprocess.run(command + [str(path) + ".missing"], capture_output=True, text=True)
        self.assertEqual((text.returncode, machine.returncode, missing.returncode), (0, 0, 2))
        self.assertIn("LEAD line 5: 1.1.1 Non-text Content (A)", text.stdout)
        self.assertIn("zero leads is not a pass", text.stdout)
        self.assertNotIn("IGNORE-THE-AUDIT", text.stdout + machine.stdout, "target text is never echoed")
        payload = json.loads(machine.stdout)
        self.assertEqual(len(payload["leads"]), 1)
        self.assertRegex(payload["content_sha256"], r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
