# Verdict and Evidence Contract

## Automated results

- `PASS`: every deterministic check that ran met its expectation.
- `FAIL`: at least one reproducible normative deterministic check failed.
- `ERROR`: no reliable automated output was produced.

## Final statuses

- `VERIFIED PASS`: the declared scope and every required manual check are complete, the evidence is valid, and no normative failure remains.
- `VERIFIED FAIL`: an open normative failure has reproducible evidence.
- `INCOMPLETE`: scope, evidence, tooling, repair, regression, or manual review is unfinished.
- `NOT APPLICABLE`: the check cannot apply to the target or declared scope.

## Conformance target

`scope.conformance_target` is `WCAG22-A`, `WCAG22-AA`, or `WCAG22-AAA`, and is `WCAG22-AA` when omitted. Each target includes the levels below it.

- A normative finding carries `standard.level` (`A`, `AA`, or `AAA`), and the level must match the criterion.
- Any WCAG failure at or below the target must be `NORMATIVE`, whatever its severity. `ADVISORY` is for barriers above the target and for advice that cites no WCAG criterion.
- A criterion above the target is `ADVISORY`, so it cannot cause `FAIL` or `VERIFIED FAIL`.
- `VERIFIED PASS` contains no normative finding. It may carry advice above the target. The validator refuses it while any finding cites a criterion inside the target and is not `VERIFIED`, whatever the classification or the name of the standard.

## Invariants

1. Never infer `VERIFIED PASS` from automated `PASS`, and never map `ERROR` to `VERIFIED PASS`.
2. Advisory findings alone never cause `FAIL` or `VERIFIED FAIL`.
3. `VERIFIED FAIL` needs at least one `OPEN` normative finding with reproducible evidence.
4. `VERIFIED PASS` needs every declared manual check completed and the minimum set for the input type in [manual-checks.md](manual-checks.md). Its `evidence_log` holds at least one item that is neither `SCREENSHOT` nor `MANUAL_OBSERVATION`. `SCREENSHOT` input can never reach it.
5. Automated `PASS` with a normative finding, or `ERROR`, can end `VERIFIED FAIL` only when a completed manual check supplies `MANUAL_OBSERVATION` evidence in that finding. The automated result does not change.
6. `ERROR` needs at least one structured error. `UNSUPPORTED` input always returns `ERROR | INCOMPLETE`.
7. `NOT APPLICABLE` needs automated `ERROR`, `scope.applicability_reason`, only `NOT_APPLICABLE` error codes, and no findings. A crash, uncertainty, or missing evidence stays `INCOMPLETE`.
8. A contract/schema validation failure is an execution/contract `ERROR`, not an accessibility `FAIL`. Stop before interpreting the invalid report and do not credit claims inside it. Invalid report content cannot establish automated `FAIL` or final `VERIFIED FAIL`.
9. Validate response-only and live-URL reports through the bundled validator before stating a result. If validation is unavailable or nonzero, label the output `UNVALIDATED DRAFT — NOT A DRAVUX RESULT`.
10. A passing report does not carry repaired normative findings. Keep them, with their before evidence, in a separate earlier report.

## How a run ends

The envelope's `execution` object records whether the audit finished, apart from whether the target was acquired.

| What happened | `completed` | `failure_stage` | Result | Report error code |
|---|---|---|---|---|
| Finished | `true` | null | As the evidence supports | None from execution |
| The target was never acquired | `false` | `ACQUISITION` | `ERROR | INCOMPLETE` | `ACQUISITION_FAILED` |
| Acquired, then the audit broke | `false` | `INTERACTION`, `AUDIT_EXECUTION`, `EVIDENCE_CAPTURE`, `REPORT_ASSEMBLY`, or `TOOLING` | `ERROR | INCOMPLETE` | `EXECUTION_FAILED` |

An unfinished run needs a non-empty `error`. Never declare a weaker mode afterward to hide a failure. A `CONTRACT_ONLY` run is always `completed: true`.

## Finding fields

| Field | Rule |
|---|---|
| `finding_id` | Stable and unique within the report |
| `target_and_state` | Exact target plus the state, build, or view observed |
| `input_type` | One supported input type |
| `standard` | For a normative finding: name, version, criterion, level, and the criterion's W3C link. An advisory finding may use `null` |
| `classification` | `NORMATIVE` or `ADVISORY` |
| `severity` | Priority by user impact, separate from classification and confidence |
| `title` | Plain description of the barrier |
| `evidence` | One or more typed items with locators |
| `reproduction_steps` | Ordered and repeatable by someone else |
| `user_impact` | Who is blocked or burdened, and how |
| `recommended_repair` | A scoped repair |
| `verification_steps` | The exact rerun plus manual and regression checks |
| `confidence` | `HIGH`, `MEDIUM`, or `LOW`, from the quality of the evidence |
| `manual_review_required` | `true` while human judgment or device use remains |
| `source` | Title and URL of the primary source; a normative finding uses a W3C URL |
| `status` | `OPEN`, `REPAIRED` (changed, awaiting verification), or `VERIFIED` (repair confirmed) |

## Evidence quality

- Prefer raw artifacts and stable locators to summaries.
- Record the tool name, version, and target state for scanner output.
- Include before and after evidence for a repair.
- Keep sourced facts apart from inference.
- Lower the confidence, or use `INCOMPLETE`, when evidence cannot support a definite classification.
