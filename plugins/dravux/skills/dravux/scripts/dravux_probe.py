#!/usr/bin/env python3
"""List places in one HTML, JSX, or CSS source file that deserve a WCAG 2.2 check.

A lead is not a finding: confirm it on the target before recording it. Zero leads is not a pass.
The file is read as text and never executed.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import namedtuple
from pathlib import Path

sys.dont_write_bytecode = True

from dravux_contract import SUPPORTED_WCAG_22_CRITERIA  # noqa: E402


MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_TAG_CHARACTERS = 20_000
TAG_START = re.compile(r"<(/?)([A-Za-z][\w.:-]*)")
ATTRIBUTE_NAME = re.compile(r"[^\s=>/{}\"']+")
EMBEDDED_CODE = re.compile(r"(?is)(<(script|style)\b[^>]*>)(.*?)(?=</\2\s*>)")
SPREAD = "{...}"  # A JSX spread can supply any attribute, so nothing on that tag is provably missing.

UNLABELLED_INPUT_TYPES = {"hidden", "submit", "button", "reset", "image"}
PERSONAL_FIELD = re.compile(
    r"(?:^|[-_.])(?:e?mail|phone|tel|mobile|(?:first|last|full|given|family|user)[-_]?name|fname|lname|name|"
    r"address|street|city|state|zip|postal(?:[-_]?code)?|country|organization|company|birth(?:day|date)|bday)[0-9]*(?:$|[-_.])"
)
STATUS_REGION = re.compile(r"(?:^|[-_])(?:toast|snackbar|notification|alert|status|(?:error|form|success)[-_]message)(?:$|[-_])")
VISIBLE_FOCUS_STYLE = re.compile(r"(?:box-shadow|border(?:-color)?|background(?:-color)?|text-decoration|outline)\s*:(?!\s*(?:none|0(?:px)?)\s*(?:!important\s*)?(?:;|$))")
# Checked against the web-features Baseline data on 2026-12-29. Popover, invoker commands, dialog
# closedby, and inert are Baseline; these two are not, so a page needs a fallback for them.
NON_BASELINE_ATTRIBUTES = ("interestfor", "focusgroup")

Tag = namedtuple("Tag", "name attributes offset closing in_label")
Lead = namedtuple("Lead", "offset criterion issue confirm")


def _blank(text):
    """Spaces of the same shape, so every offset still points at the original line."""
    return re.sub(r"[^\n]", " ", text)


def _skip_braces(text, index, limit):
    """Index just past the brace expression that opens at index, ignoring braces inside strings."""
    depth, quote = 0, ""
    while index < limit:
        character = text[index]
        if quote:
            if character == "\\":
                index += 1
            elif character == quote:
                quote = ""
        elif character in "\"'`":
            quote = character
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return limit


def _read_attributes(text, index):
    """Parse one tag's attributes from HTML or JSX: lowercase name -> value text (empty when bare)."""
    attributes = {}
    limit = min(len(text), index + MAX_TAG_CHARACTERS)
    while index < limit and text[index] != ">":
        if text[index] == "{":
            index = _skip_braces(text, index, limit)
            attributes[SPREAD] = ""
            continue
        name = ATTRIBUTE_NAME.match(text, index, limit)
        if name is None:
            index += 1
            continue
        index = name.end()
        value = re.compile(r"\s*=\s*").match(text, index, limit)
        content = ""
        if value is not None:
            index = value.end()
            opener = text[index : index + 1]
            if opener == "{":
                end = _skip_braces(text, index, limit)
            elif opener in ("'", '"') and opener:
                closing = text.find(opener, index + 1, limit)
                end = limit if closing < 0 else closing + 1
            else:
                end = re.compile(r"[^\s>]*").match(text, index, limit).end()
            content = text[index:end].strip("\"'")
            index = end
        attributes.setdefault(name.group().lower(), content)
    return attributes, index


def scan_tags(text):
    """Every start and end tag in order, with whether it sits inside a label element."""
    tags, index, labels = [], 0, 0
    while True:
        start = TAG_START.search(text, index)
        if start is None:
            return tags
        attributes, index = _read_attributes(text, start.end())
        name, closing = start.group(2), bool(start.group(1))
        if name.lower() == "label" and text[index - 1] != "/":
            labels = max(0, labels - 1) if closing else labels + 1
        tags.append(Tag(name, attributes, start.start(), closing, labels > 0))


def _document_leads(text, tags, is_page):
    for tag in tags:
        if tag.name == "html" and SPREAD not in tag.attributes and not tag.attributes.get("lang", "").strip():
            yield Lead(tag.offset, "3.1.1 Language of Page", "html has no lang value",
                       "read the rendered lang attribute and compare it with the page's language")
        if tag.name == "meta" and tag.attributes.get("name", "").lower() == "viewport":
            settings = dict(
                (part.partition("=")[0].strip(), part.partition("=")[2].strip())
                for part in re.split(r"[,;]", tag.attributes.get("content", "").lower())
            )
            scale = re.match(r"[0-9.]+", settings.get("maximum-scale", ""))
            try:
                capped = scale is not None and float(scale.group()) < 2
            except ValueError:
                capped = False
            if settings.get("user-scalable") in ("no", "0") or capped:
                yield Lead(tag.offset, "1.4.4 Resize Text", "viewport settings block or cap zoom below 200%",
                           "zoom to 200% on a touch device")
    if is_page and not re.search(r"<title\b[^>]*>\s*[^<\s]", re.sub(r"(?is)<svg\b.*?</svg\s*>", "", text), re.I):
        yield Lead(0, "2.4.2 Page Titled", "no non-empty title element", "read document.title after the page loads")


def _tag_leads(tag, label_targets):
    name, attributes = tag.name, tag.attributes
    role, generic = attributes.get("role", ""), name in ("div", "span")
    named = any(attributes.get(key) for key in ("aria-label", "aria-labelledby", "title"))
    if name == "img" and "alt" not in attributes and role not in ("none", "presentation"):
        yield Lead(tag.offset, "1.1.1 Non-text Content", "img has no alt attribute",
                   "decide whether the image is meaningful or decorative in context")
    if generic and "onclick" in attributes:
        keyboard = any(key in attributes for key in ("onkeydown", "onkeyup", "onkeypress"))
        if not (keyboard and "tabindex" in attributes):
            yield Lead(tag.offset, "2.1.1 Keyboard", f"clickable {name} lacks tabindex or a key handler",
                       "reach and activate it with only the keyboard")
        if not role:
            yield Lead(tag.offset, "4.1.2 Name, Role, Value", f"clickable {name} has no role",
                       "read its role and name in the accessibility tree")
    if generic and "popover" in attributes and not (role and named):
        yield Lead(tag.offset, "4.1.2 Name, Role, Value", f"{name} popover lacks an explicit role or accessible name",
                   "read the open popover's role and name in the accessibility tree")
    kind = attributes.get("type", "text").lower()
    if name in ("input", "select", "textarea") and kind not in UNLABELLED_INPUT_TYPES:
        if not (named or tag.in_label or (attributes.get("id") and attributes["id"] in label_targets)):
            yield Lead(tag.offset, "3.3.2 Labels or Instructions", f"{name} has no associated label",
                       "check for a visible label and an accessible name; a placeholder is neither")
        field = any(PERSONAL_FIELD.search(attributes.get(key, "").lower()) for key in ("name", "id"))
        if (field or kind in ("email", "tel", "password")) and attributes.get("autocomplete", "off").lower() == "off":
            yield Lead(tag.offset, "1.3.5 Identify Input Purpose", f"{name} may collect personal data without autocomplete",
                       "if it asks about the user, add the matching autocomplete token")
    classes = re.split(r"[\s\"'`{}(),]+", attributes.get("class", "") + " " + attributes.get("classname", ""))
    if any(item.split(":")[-1] in ("outline-none", "outline-0") for item in classes) and not any(
        item.startswith(("focus:", "focus-visible:", "focus-within:")) and not item.endswith(("outline-none", "outline-0"))
        for item in classes
    ):
        yield Lead(tag.offset, "2.4.7 Focus Visible", f"{name} removes its outline with no focus-visible replacement",
                   "tab to it and look for a visible indicator")
    if name in ("div", "span", "p", "section", "ul", "li") and not role and "aria-live" not in attributes:
        if any(STATUS_REGION.search(item.lower()) for item in classes + [attributes.get("id", "")]):
            yield Lead(tag.offset, "4.1.3 Status Messages", f"{name} looks like a status message without a live region",
                       "trigger the message and confirm a screen reader announces it without moving focus")
    for attribute in NON_BASELINE_ATTRIBUTES:
        if attribute in attributes:
            yield Lead(tag.offset, None, f"{attribute} is not supported in every major browser",
                       "confirm the feature still works with a keyboard and assistive technology where it is unsupported")


def _pattern_leads(text, tags, styles):
    for tag in tags:
        handler = tag.attributes.get("onpaste", "")
        if re.search(r"preventDefault|return\s+false", handler):
            yield Lead(tag.offset, "3.3.8 Accessible Authentication (Minimum)", f"{tag.name} blocks paste",
                       "paste a password or code from a password manager")
    for match in re.finditer(r"addEventListener\(\s*['\"`]paste['\"`][^;]{0,400}?preventDefault", text):
        yield Lead(match.start(), "3.3.8 Accessible Authentication (Minimum)", "a paste listener cancels the paste",
                   "paste a password or code from a password manager")
    rules = list(re.finditer(r"([^{}]+)\{([^{}]*)\}", styles))
    if any(":focus-visible" in rule[1] and ":not(" not in rule[1] and VISIBLE_FOCUS_STYLE.search(rule[2]) for rule in rules):
        return
    for rule in rules:
        if ":not(:focus-visible)" in rule[1] or VISIBLE_FOCUS_STYLE.search(rule[2]):
            continue
        if re.search(r"outline(?:-style|-width)?\s*:\s*(?:none|0)\b", rule[2]):
            yield Lead(rule.start(2), "2.4.7 Focus Visible", "a style rule removes the outline with no replacement",
                       "tab to the affected controls and look for a visible indicator")


def _native_features(tags):
    """Native elements that already manage focus and semantics, so nobody demands redundant ARIA."""
    for tag in tags:
        if tag.name == "dialog":
            yield tag.offset, "dialog: showModal() supplies the dialog role, modality, and focus containment"
        for attribute in ("popovertarget", "commandfor"):
            if attribute in tag.attributes:
                yield tag.offset, f"{attribute}: the browser supplies the expanded state and focus return"
        if "inert" in tag.attributes:
            yield tag.offset, "inert: hides content from focus and assistive technology without aria-hidden"


def probe_source(text, suffix):
    """Return leads and recognized native features, each with a 1-based line number."""
    markup = re.sub(r"(?s)<!--.*?-->|\{/\*.*?\*/\}", lambda match: _blank(match[0]), text)
    if suffix == ".css":
        tags, styles = [], markup
    else:
        without_code = EMBEDDED_CODE.sub(lambda match: match[1] + _blank(match[3]), markup)
        tags = [tag for tag in scan_tags(without_code) if not tag.closing]
        styles, position = "", 0
        for match in EMBEDDED_CODE.finditer(markup):
            if match[2].lower() == "style":
                styles += _blank(markup[position : match.start(3)]) + match[3]
                position = match.end(3)
    styles = re.sub(r"(?s)/\*.*?\*/", lambda match: _blank(match[0]), styles)
    label_targets = {tag.attributes.get("for") or tag.attributes.get("htmlfor") for tag in tags if tag.name == "label"}
    leads = list(_document_leads(markup, tags, suffix in (".html", ".htm")))
    for tag in tags:
        if SPREAD not in tag.attributes:
            leads.extend(_tag_leads(tag, label_targets))
    leads.extend(_pattern_leads(markup, tags, styles))
    line = lambda offset: text.count("\n", 0, offset) + 1  # noqa: E731
    return {
        "leads": [
            {
                "line": line(lead.offset),
                "criterion": lead.criterion,
                "level": SUPPORTED_WCAG_22_CRITERIA[lead.criterion]["level"] if lead.criterion else None,
                "issue": lead.issue,
                "confirm": lead.confirm,
            }
            for lead in sorted(leads, key=lambda lead: lead.offset)
        ],
        "native_features": [{"line": line(offset), "note": note} for offset, note in _native_features(tags)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="one HTML, JSX, TSX, or CSS file")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()
    try:
        with args.source.open("rb") as stream:
            payload = stream.read(MAX_SOURCE_BYTES + 1)
        if len(payload) > MAX_SOURCE_BYTES:
            raise ValueError(f"source exceeds {MAX_SOURCE_BYTES} bytes")
    except (OSError, ValueError) as exc:
        print("ERROR: " + json.dumps(str(exc)), file=sys.stderr)
        return 2
    result = probe_source(payload.decode("utf-8", errors="replace"), args.source.suffix.lower())
    result["content_sha256"] = hashlib.sha256(payload).hexdigest()
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    for lead in result["leads"]:
        label = f"{lead['criterion']} ({lead['level']})" if lead["criterion"] else "Browser support"
        print(f"LEAD line {lead['line']}: {label}: {lead['issue']}. To confirm: {lead['confirm']}.")
    for feature in result["native_features"]:
        print(f"NATIVE line {feature['line']}: {feature['note']}.")
    print(f"PROBED: {len(result['leads'])} lead(s), sha256 {result['content_sha256']}")
    print("A lead is not a finding, and zero leads is not a pass.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
