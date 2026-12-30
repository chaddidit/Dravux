# Input Capabilities

Choose the input type, run the checks that fit it, and record the exact tools used. The check IDs are defined in [manual-checks.md](manual-checks.md).

| Input type | Automated checks | What they cannot show | Evidence to record | Errors to expect |
|---|---|---|---|---|
| `WEBSITE` | DOM and accessibility-tree rules, computed styles, metadata, scripted states | Full conformance, screen-reader quality, unvisited states | URL, viewport, state, time, tool and version, selector, excerpt | Unreachable page, blocked sign-in, incomplete render |
| `SOURCE_CODE` | Static patterns, attributes, tokens, existing lint and tests | Names after render, focus, runtime semantics | File, line, exact excerpt, command | Parse or build failure, missing dependency |
| `MARKDOWN`, `STRUCTURED_CONTENT` | Heading, link, and image metadata; schema checks | Meaning, link purpose, quality of alternatives | File and line, or JSON pointer | Malformed input, missing schema |
| `SVG`, `IMAGE_METADATA` | Parsing, title, description, role, deterministic contrast | Purpose and equivalence; OCR is not semantics | File, element, rendered preview, use context | Corrupt file, missing context |
| `PDF` | Metadata, tag structure, text extraction, rendering | Reading order from a picture or from OCR text | File hash, page, tool, structural output | Encryption, no tag-capable tool |
| `SCREENSHOT` | Dimensions, color sampling, contrast calculation | DOM, names, focus, keyboard, or assistive technology | File, crop, state, calculation inputs | Missing state, compression, ambiguous pixels |
| `GITHUB_ARTIFACT` | Diff, source, schema, workflow, and scanner-result inspection | Runtime behavior or whether the ref is in production | Repository, ref, commit, file and line, or run | Missing checkout, permissions, stale ref |
| `UNSUPPORTED` | None | Everything | Description and the attempted reader | Always `ERROR | INCOMPLETE` |

Never improvise a reader for a proprietary binary design file; classify it `UNSUPPORTED` and ask for a supported export. Do not run untrusted code to inspect it. When only part of an input can be evaluated, declare the rest in `scope.excluded`.

## Converted text (`SOURCE_TEXT`)

For a public page without a browser or scanner, declare `SOURCE_TEXT` or `RAW_SOURCE` and get the user's acceptance before retrieval. Then follow the retrieval policy in [live-url-and-github.md](live-url-and-github.md).

`SOURCE_TEXT` supports text observations and potential advisory hypotheses only. Each finding must be `ADVISORY` with `standard` null, `LOW` confidence, a title that begins `Potential: `, and `SOURCE` or `TOOL_OUTPUT` evidence. The run ends `INCOMPLETE`. Converted text cannot establish attributes, landmarks, accessible names, DOM relationships, computed styles, contrast, keyboard behavior, announcements, responsive states, or motion.

## Static probe

```bash
python3 <skill-root>/scripts/dravux_probe.py path/to/page.html
```

Add `--json` for machine-readable output. It reads HTML, CSS, JSX, and TSX without running them. It looks for a missing `lang`, `<title>`, or `alt`, blocked zoom, cancelled paste, removed focus outlines, clickable `<div>` and `<span>` elements, unlabelled inputs, missing `autocomplete` on personal fields, status text without a live region, and unnamed popovers. A lead is a place to look, not a finding, and zero leads is not a pass.

### Modern HTML that already works

Do not ask for redundant ARIA or custom scripts when these native features are present:

- `<dialog>` opened with `showModal()` supplies the dialog role, modality, focus containment, and Escape. It still needs an accessible name.
- `popovertarget` and `commandfor` on a `<button>` supply the expanded state and focus return.
- `inert` removes content from focus and the accessibility tree.

Do look at these:

- A generic `<div popover>` has no role or name of its own. It needs an explicit `role` and accessible name.
- Attributes that are not yet Baseline, such as `interestfor` and `focusgroup`, need a fallback that works without them.

## Rendered probes

Use these only when the session has a rendered DOM. They assume the user's own Playwright and axe-core; Dravux bundles neither. Record the versions.

### axe-core

`target-size` is disabled by default, so ask for the WCAG 2.2 tags:

```js
const results = await new AxeBuilder({ page })
  .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
  .analyze();
// results.violations: confirm each one, then record a finding.
// results.incomplete: a person must review each one. It is never a pass.
```

### Media settings

Repeat the visual checks in each setting, because a page can pass in one and fail in another:

```js
for (const media of [
  { reducedMotion: 'reduce' },
  { forcedColors: 'active' },
  { contrast: 'more' },
]) {
  await page.emulateMedia({ reducedMotion: null, forcedColors: null, contrast: null, ...media });
  await page.screenshot({ path: `${outputDir}/${Object.keys(media)[0]}.png`, fullPage: true });
}
```

### Focus order and obscured focus (2.4.3, 2.4.7, 2.4.11)

Walk the page forward, then backward. `hidden` marks a focused element with no visible point, which is a lead for 2.4.11:

```js
async function walk(page, key, limit = 200) {
  const stops = [];
  for (let index = 0; index < limit; index += 1) {
    await page.keyboard.press(key);
    const stop = await page.evaluate(() => {
      const element = document.activeElement;
      if (!element || element === document.body) return null;
      const box = element.getBoundingClientRect();
      const inset = (size) => Math.min(2, size / 2);
      const points = [
        [box.left + box.width / 2, box.top + box.height / 2],
        [box.left + inset(box.width), box.top + inset(box.height)],
        [box.right - inset(box.width), box.top + inset(box.height)],
        [box.left + inset(box.width), box.bottom - inset(box.height)],
        [box.right - inset(box.width), box.bottom - inset(box.height)],
      ];
      const visible = points.some(([x, y]) => {
        const top = document.elementFromPoint(x, y);
        return top && (element.contains(top) || top.contains(element));
      });
      return { html: element.outerHTML.slice(0, 120), hidden: !visible };
    });
    if (!stop) break;
    stops.push(stop);
  }
  return stops;
}
const forward = await walk(page, 'Tab');
const backward = await walk(page, 'Shift+Tab');
```

Sampling five points can miss a partly covered element. A person confirms every `hidden` result and the order itself.

### Text spacing (1.4.12)

Apply the four values together, then compare for clipped, overlapping, or missing text:

```js
await page.addStyleTag({ content: `
  * { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }
  p { margin-bottom: 2em !important; }
` });
const clipped = await page.evaluate(() => [...document.querySelectorAll('body *')]
  .filter((element) => {
    const style = getComputedStyle(element);
    const cut = (overflow) => overflow === 'hidden' || overflow === 'clip';
    return element.textContent.trim() && (
      (cut(style.overflowY) && element.scrollHeight > element.clientHeight + 1) ||
      (cut(style.overflowX) && element.scrollWidth > element.clientWidth + 1));
  })
  .map((element) => element.outerHTML.slice(0, 120)));
```

### Target size (2.5.8 and 2.5.5)

2.5.8 is Level AA and asks for 24 by 24 CSS pixels. 2.5.5 is Level AAA and asks for 44 by 44, so a target between the two is `ADVISORY` unless the conformance target is `WCAG22-AAA`:

```js
const small = await page.evaluate(() => [...document.querySelectorAll(
  'a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=link], [tabindex]')]
  .map((element) => ({ element, box: element.getBoundingClientRect() }))
  .filter(({ box }) => box.width > 0 && box.height > 0 && (box.width < 44 || box.height < 44))
  .map(({ element, box }) => ({
    html: element.outerHTML.slice(0, 120),
    size: `${Math.round(box.width)}x${Math.round(box.height)}`,
    criterion: box.width < 24 || box.height < 24 ? '2.5.8' : '2.5.5',
  })));
```

Before reporting 2.5.8, rule out its exceptions: enough spacing around the target, an equivalent control on the page, a target inside a sentence, a size set by the browser, and an essential presentation.
