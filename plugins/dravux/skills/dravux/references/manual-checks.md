# Manual Checks

A person performs these checks. Declare them by ID before automation runs, then record who tested, where, and what they observed.

## The 16 standard checks

Receipts print the plain label with the ID beside it.

| ID | Plain label | What the person does |
|---|---|---|
| `keyboard-navigation` | Use every control with only a keyboard | Reach, operate, and leave every control. Confirm there is no trap and no pointer-only path. |
| `focus-order-and-visibility` | Follow keyboard focus and confirm its order and visibility | Tab forward and back. Confirm the order matches meaning, the indicator is visible, and nothing covers it. Check where focus lands after dialogs, menus, and removed content. |
| `pointer-and-touch-inputs` | Try taps, drags, and gestures, including the single-pointer alternatives | Confirm dragging, path-based gestures, and motion have a simple alternative, targets are easy to hit, and a press can be cancelled. |
| `forms-errors-and-auth` | Complete the forms, trigger their errors, and sign in | Confirm labels, instructions, error text, and suggestions. Paste a password or code, and confirm nothing is asked for twice. |
| `screen-reader-semantics` | Listen to the page with a screen reader | Use the agreed browser and screen reader. Confirm names, roles, states, errors, live announcements, and reading order. |
| `bypass-and-navigation-consistency` | Skip repeated blocks and compare navigation across pages | Use skip links, headings, and landmarks. Compare navigation, names, and help across pages. |
| `contrast-and-color-use` | Check contrast and color use in every rendered state | Include hover, focus, error, disabled, dark, and forced-colors states. Confirm color is never the only signal. |
| `zoom-reflow-and-text-spacing` | Zoom, reflow, and widen the text spacing without losing content | Test 200% zoom, 320 CSS pixels wide, both orientations, and wider text spacing. |
| `motion-timing-and-flashing` | Check motion, time limits, and flashing | Turn on reduced motion. Confirm moving content can stop, time limits can extend, and nothing flashes. |
| `time-based-media` | Play the audio and video with captions, transcripts, and descriptions | Judge accuracy, timing, speaker labels, and whether descriptions cover the visuals that matter. |
| `content-purpose-and-alternatives` | Judge whether the text alternatives match what the content means | Compare alternatives, headings, link text, and labels with their purpose in context. |
| `cognitive-clarity-and-i18n` | Check that wording, instructions, and languages are clear | Check plain wording, predictability, recovery, sensory load, translated meaning, and text expansion. |
| `pdf-structure-and-at` | Read the PDF with assistive technology and check its structure | Check tags, headings, reading order, lists, tables, links, language, and form fields. |
| `svg-and-visual-equivalence` | Compare the graphic with its text equivalent | Confirm a person who cannot see the graphic gets the same information. |
| `design-intent-vs-production` | Compare the design's intent with the shipped page | Check focus order, states, sizes, labels, and motion notes against the product. A design file is not proof of production behavior. |
| `disabled-user-testing` | Test with disabled people | Run it when risk and scope call for it. Synthetic personas and AI feedback do not replace people. |

For a flow the list does not cover, declare `custom:<slug>`, such as `custom:checkout-with-saved-card`. Use lowercase letters, digits, and single hyphens.

## Minimum for `VERIFIED PASS`

| Input type | Checks that must be declared and completed |
|---|---|
| `WEBSITE` | `keyboard-navigation`, `focus-order-and-visibility`, `screen-reader-semantics`, `contrast-and-color-use`, `zoom-reflow-and-text-spacing`, `content-purpose-and-alternatives` |
| `SOURCE_CODE` | `keyboard-navigation`, `screen-reader-semantics` |
| `MARKDOWN`, `STRUCTURED_CONTENT` | `content-purpose-and-alternatives` |
| `SVG`, `IMAGE_METADATA` | `svg-and-visual-equivalence`, `content-purpose-and-alternatives` |
| `PDF` | `pdf-structure-and-at`, `content-purpose-and-alternatives` |
| `SCREENSHOT` | `VERIFIED PASS` is not available |

Every other input type needs at least one declared and completed check.

A check that truly cannot apply is left out by adding `<check-id>: <reason>` to `scope.excluded`, for example `keyboard-navigation: the page has no interactive content`. An ID without a reason leaves nothing out, and lack of time or equipment is not a reason.

## Record the observation

Each completed check needs at least one evidence item of type `MANUAL_OBSERVATION`. Its `manual_check_id` must exactly match an ID that is both declared and completed, and the preflight must declare `manual_evidence`. A description or locator never binds evidence to a check. Four optional fields make the observation easier to repeat:

```json
{
  "type": "MANUAL_OBSERVATION",
  "manual_check_id": "keyboard-navigation",
  "description": "Every control was reached and operated with Tab, Shift+Tab, Enter, and Space.",
  "locator": "Checkout page, signed-out state",
  "tester": "Name or role of the person who tested",
  "environment": "Firefox on Windows 11",
  "viewport": "1280x800",
  "result": "PASS"
}
```

`result` is `PASS`, `FAIL`, or `INCONCLUSIVE`. Only `PASS` can support `VERIFIED PASS`. The tester is always a person, never the auditing model or a Roundtable reviewer.

## Completion rule

Do not complete a check because it is inconvenient, unavailable, or out of time; leave it pending. Pending checks block `VERIFIED PASS`; they do not erase an independently established `VERIFIED FAIL` supported by reproducible normative evidence.
