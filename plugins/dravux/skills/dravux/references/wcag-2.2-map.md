# WCAG 2.2 Routing Map

Use this map to find the likely criterion, then confirm its wording, exceptions, and applicability in the normative [WCAG 2.2 Recommendation](https://www.w3.org/TR/WCAG22/).

The report contract knows all 86 success criteria: 31 at Level A, 24 at Level AA, and 31 at Level AAA. Copy the criterion exactly as written here into `standard.success_criterion`, copy its level into `standard.level`, and use `https://www.w3.org/TR/WCAG22/#` plus the anchor as `standard.url`.

WCAG 2.2 removed 4.1.1 Parsing, so the validator rejects it. Cite the criterion the parsing problem actually breaks, usually 1.3.1 or 4.1.2.

## Perceivable

| Criterion | Level | Anchor | Common barrier |
|---|---|---|---|
| 1.1.1 Non-text Content | A | `non-text-content` | Missing or unsuitable text alternative |
| 1.2.1 Audio-only and Video-only (Prerecorded) | A | `audio-only-and-video-only-prerecorded` | No transcript or equivalent |
| 1.2.2 Captions (Prerecorded) | A | `captions-prerecorded` | Missing or inaccurate captions |
| 1.2.3 Audio Description or Media Alternative (Prerecorded) | A | `audio-description-or-media-alternative-prerecorded` | Visual information never described |
| 1.2.4 Captions (Live) | AA | `captions-live` | Live stream without captions |
| 1.2.5 Audio Description (Prerecorded) | AA | `audio-description-prerecorded` | No audio description track |
| 1.2.6 Sign Language (Prerecorded) | AAA | `sign-language-prerecorded` | No sign language version |
| 1.2.7 Extended Audio Description (Prerecorded) | AAA | `extended-audio-description-prerecorded` | Pauses too short for the description |
| 1.2.8 Media Alternative (Prerecorded) | AAA | `media-alternative-prerecorded` | No full text alternative for video |
| 1.2.9 Audio-only (Live) | AAA | `audio-only-live` | Live audio without a text alternative |
| 1.3.1 Info and Relationships | A | `info-and-relationships` | Structure shown visually but not in code |
| 1.3.2 Meaningful Sequence | A | `meaningful-sequence` | Code order changes the meaning |
| 1.3.3 Sensory Characteristics | A | `sensory-characteristics` | Instructions rely on shape, place, or sound |
| 1.3.4 Orientation | AA | `orientation` | Locked to portrait or landscape |
| 1.3.5 Identify Input Purpose | AA | `identify-input-purpose` | Personal field without `autocomplete` |
| 1.3.6 Identify Purpose | AAA | `identify-purpose` | Purpose of icons or regions not in code |
| 1.4.1 Use of Color | A | `use-of-color` | Color is the only signal |
| 1.4.2 Audio Control | A | `audio-control` | Sound plays with no way to stop it |
| 1.4.3 Contrast (Minimum) | AA | `contrast-minimum` | Low text contrast |
| 1.4.4 Resize Text | AA | `resize-text` | Zoom blocked, or text lost at 200% |
| 1.4.5 Images of Text | AA | `images-of-text` | Text delivered as a picture |
| 1.4.6 Contrast (Enhanced) | AAA | `contrast-enhanced` | Text contrast below 7:1 |
| 1.4.7 Low or No Background Audio | AAA | `low-or-no-background-audio` | Background sound masks speech |
| 1.4.8 Visual Presentation | AAA | `visual-presentation` | Long lines or justified text the user cannot change |
| 1.4.9 Images of Text (No Exception) | AAA | `images-of-text-no-exception` | Any non-decorative image of text |
| 1.4.10 Reflow | AA | `reflow` | Two-way scrolling at 320 CSS pixels |
| 1.4.11 Non-text Contrast | AA | `non-text-contrast` | Faint control border, icon, or focus ring |
| 1.4.12 Text Spacing | AA | `text-spacing` | Text clipped when spacing is widened |
| 1.4.13 Content on Hover or Focus | AA | `content-on-hover-or-focus` | Tooltip cannot be dismissed, reached, or kept open |

## Operable

| Criterion | Level | Anchor | Common barrier |
|---|---|---|---|
| 2.1.1 Keyboard | A | `keyboard` | Function works only with a pointer |
| 2.1.2 No Keyboard Trap | A | `no-keyboard-trap` | Focus cannot leave a component |
| 2.1.3 Keyboard (No Exception) | AAA | `keyboard-no-exception` | Path-based function without a keyboard route |
| 2.1.4 Character Key Shortcuts | A | `character-key-shortcuts` | Single-key shortcut cannot be turned off |
| 2.2.1 Timing Adjustable | A | `timing-adjustable` | Time limit cannot be extended |
| 2.2.2 Pause, Stop, Hide | A | `pause-stop-hide` | Moving content cannot be paused |
| 2.2.3 No Timing | AAA | `no-timing` | Task depends on a time limit |
| 2.2.4 Interruptions | AAA | `interruptions` | Alerts cannot be postponed |
| 2.2.5 Re-authenticating | AAA | `re-authenticating` | Work lost when a session expires |
| 2.2.6 Timeouts | AAA | `timeouts` | No warning that inactivity loses data |
| 2.3.1 Three Flashes or Below Threshold | A | `three-flashes-or-below-threshold` | Content flashes more than three times a second |
| 2.3.2 Three Flashes | AAA | `three-flashes` | Any flashing above three times a second |
| 2.3.3 Animation from Interactions | AAA | `animation-from-interactions` | Motion on interaction cannot be turned off |
| 2.4.1 Bypass Blocks | A | `bypass-blocks` | No way past repeated content |
| 2.4.2 Page Titled | A | `page-titled` | Missing or generic page title |
| 2.4.3 Focus Order | A | `focus-order` | Focus moves in an illogical order |
| 2.4.4 Link Purpose (In Context) | A | `link-purpose-in-context` | Link purpose unclear even in context |
| 2.4.5 Multiple Ways | AA | `multiple-ways` | Only one way to find a page |
| 2.4.6 Headings and Labels | AA | `headings-and-labels` | Heading or label does not describe its topic |
| 2.4.7 Focus Visible | AA | `focus-visible` | Focus indicator removed or invisible |
| 2.4.8 Location | AAA | `location` | No sign of where the page sits in the site |
| 2.4.9 Link Purpose (Link Only) | AAA | `link-purpose-link-only` | Link text unclear on its own |
| 2.4.10 Section Headings | AAA | `section-headings` | Long content without section headings |
| 2.4.11 Focus Not Obscured (Minimum) | AA | `focus-not-obscured-minimum` | Sticky header fully covers the focused element |
| 2.4.12 Focus Not Obscured (Enhanced) | AAA | `focus-not-obscured-enhanced` | Any part of the focused element is covered |
| 2.4.13 Focus Appearance | AAA | `focus-appearance` | Focus indicator too small or too faint |
| 2.5.1 Pointer Gestures | A | `pointer-gestures` | Swipe or pinch without a simple alternative |
| 2.5.2 Pointer Cancellation | A | `pointer-cancellation` | Action fires on press and cannot be cancelled |
| 2.5.3 Label in Name | A | `label-in-name` | Visible label missing from the accessible name |
| 2.5.4 Motion Actuation | A | `motion-actuation` | Shaking or tilting is the only way |
| 2.5.5 Target Size (Enhanced) | AAA | `target-size-enhanced` | Target smaller than 44 by 44 CSS pixels |
| 2.5.6 Concurrent Input Mechanisms | AAA | `concurrent-input-mechanisms` | Page blocks switching between touch, mouse, and keyboard |
| 2.5.7 Dragging Movements | AA | `dragging-movements` | Drag without a single-pointer alternative |
| 2.5.8 Target Size (Minimum) | AA | `target-size-minimum` | Target smaller than 24 by 24 CSS pixels without an exception |

## Understandable

| Criterion | Level | Anchor | Common barrier |
|---|---|---|---|
| 3.1.1 Language of Page | A | `language-of-page` | Missing or wrong `lang` |
| 3.1.2 Language of Parts | AA | `language-of-parts` | Foreign passage not marked |
| 3.1.3 Unusual Words | AAA | `unusual-words` | Jargon without a definition |
| 3.1.4 Abbreviations | AAA | `abbreviations` | Abbreviation never expanded |
| 3.1.5 Reading Level | AAA | `reading-level` | Advanced text without a simpler version |
| 3.1.6 Pronunciation | AAA | `pronunciation` | Meaning depends on an unstated pronunciation |
| 3.2.1 On Focus | A | `on-focus` | Focus alone changes the context |
| 3.2.2 On Input | A | `on-input` | Changing a field unexpectedly submits or navigates |
| 3.2.3 Consistent Navigation | AA | `consistent-navigation` | Navigation order changes between pages |
| 3.2.4 Consistent Identification | AA | `consistent-identification` | Same function named differently |
| 3.2.5 Change on Request | AAA | `change-on-request` | Context changes without a request |
| 3.2.6 Consistent Help | A | `consistent-help` | Help moves between pages |
| 3.3.1 Error Identification | A | `error-identification` | Error not named in text |
| 3.3.2 Labels or Instructions | A | `labels-or-instructions` | Missing label or format instruction |
| 3.3.3 Error Suggestion | AA | `error-suggestion` | Known fix not offered |
| 3.3.4 Error Prevention (Legal, Financial, Data) | AA | `error-prevention-legal-financial-data` | No review or undo for a binding action |
| 3.3.5 Help | AAA | `help` | No context-sensitive help |
| 3.3.6 Error Prevention (All) | AAA | `error-prevention-all` | No review or undo for a submission |
| 3.3.7 Redundant Entry | A | `redundant-entry` | Same information asked for twice in one process |
| 3.3.8 Accessible Authentication (Minimum) | AA | `accessible-authentication-minimum` | Paste blocked, or a puzzle or memory test to sign in |
| 3.3.9 Accessible Authentication (Enhanced) | AAA | `accessible-authentication-enhanced` | Object or personal-content recognition to sign in |

## Robust

| Criterion | Level | Anchor | Common barrier |
|---|---|---|---|
| 4.1.2 Name, Role, Value | A | `name-role-value` | Control without a name, role, or state |
| 4.1.3 Status Messages | AA | `status-messages` | Message appears but is never announced |

## Classification guard

A barrier outside these criteria can still matter. Record it as `ADVISORY`. Treat inclusive-design, usability, and cognitive-load advice the same way, and describe WCAG 3 as an incomplete draft that sets no requirement.
