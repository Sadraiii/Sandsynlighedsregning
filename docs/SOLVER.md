# Problem Solver (contract)

Paste an exam question; the solver answers "how do I get to the answer" in
sections A to G, with an origin label on every part. Fully offline and
deterministic: method templates per problem type, SymPy for arithmetic,
official DTU material shown verbatim when the pasted text matches an archive
question. No LLM is used; the `generated` origin exists so a future optional
local model can never be mistaken for official or verified content.

## Origins (`solver/model.py: Origin`)

| value | meaning | UI label |
| --- | --- | --- |
| `official_solution` | verbatim from an imported DTU worked solution | Official solution |
| `official_answer` | an imported DTU answer key | Official answer |
| `course_source` | formula/fact with a Pitman or lecture reference | Course reference |
| `verified_derivation` | computed by SymPy from numbers quoted from the question | Verified derivation |
| `method_template` | curated method text shipped with the app | Method template |
| `generated` | local LLM text (not produced today) | Generated, unverified |

Rules: a number is only used if it is quoted verbatim from the pasted text
(`Given.quote`). If a template cannot assign every given unambiguously,
`Extraction.complete` is false, no result is computed, and the notes say what
to read from the text. A computed result is compared with the options and with
the official answer; disagreement is shown, never hidden.

## Layout

```
solver/model.py         dataclasses + Origin (the contract)
solver/quantities.py    normalise(), find_quantities(), parse_value()
solver/templates/       one module per problem type, each exports TEMPLATE; listed in templates/__init__.py ALL
solver/classify.py      rank templates for a text (trigger weights; uses the classification table if filled)
solver/engine.py        solve(conn, text, question_id=None) -> dict (JSON below)
api/app.py              POST /solve, GET /solver/templates
app/src/pages/SolverPage.tsx   split screen
```

## `POST /solve`

Request `{"text": "...", "question_id": 123 | null, "template_id": "..." | null}`.
`template_id` lets the user override the recognised type.

Response:

```jsonc
{
  "input": {"text": "...", "normalised": "..."},
  "match": null | {               // archive question the pasted text matches
    "question_id": 1, "exam": {"id": 1, "label": "17 Dec 2020", "date": "2020-12-17"},
    "question_no": 3, "problem_no": 2, "language": "da", "confidence": "exact" | "likely",
    "citation": {"document_id": 1, "filename": "eks17_12_20.pdf", "page": 2},
    "options": [{"option_no": 1, "text": "8/15"}]
  },
  "source_page": null | {"document_id": 1, "filename": "...", "page": 2},  // left pane PDF
  "candidates": [{"id": "conditional.multiplication_rule", "name_en": "...", "name_da": "...",
                  "topic_code": "1.4", "score": 3.5, "cues": ["..."]}],
  "template": null | {"id": "...", "name_en": "...", "name_da": "...", "topic_code": "1.4",
                      "refs": [Ref]},
  "sections": {
    "A": {"items": [Item]},                                    // identification
    "B": {"givens": [Given], "asked": "latex", "asked_meaning": "...", "complete": true, "notes": ["..."]},
    "C": {"items": [Item]},                                    // method choice
    "D": {"formulas": [Formula]},
    "E": {"official": [{"document_id": 1, "filename": "...", "page": 2, "text": "...",
                        "origin": "official_solution"}],
          "steps": [Step]},
    "F": {"result": null | {"value": Value, "origin": "verified_derivation", "matched_option": 5 | null},
          "official_answer": null | {"option": 5, "sources": [OfficialAnswer]},
          "agreement": "agrees" | "disagrees" | "no_official" | "not_computed",
          "traps": [Item]},
    "G": {"similar": [{"question_id": 1, "exam": {...}, "question_no": 3, "snippet": "...",
                       "same_type": true, "reason": "same problem type: ...",
                       "official_answer": 5 | null,
                       "solution": null | {"document_id": 1, "filename": "...", "page": 2}}]}
  },
  "warnings": ["..."]
}
```

`Item = {"text", "origin", "latex": null, "refs": [Ref]}`,
`Ref = {"label", "kind", "pitman_page", "document_id", "page"}`,
`Given = {"symbol", "value": Value|null, "meaning", "quote", "origin"}`,
`Step = {"description", "latex", "substituted", "value": Value|null, "origin"}`,
`Formula = {"name", "latex", "refs", "condition", "origin"}` (origin `course_source` when it has refs, else `method_template`),
`Value = {"latex", "text", "float"}`; `OfficialAnswer` as in `/questions/{id}`.

## `GET /solver/templates`

`[{"id", "name_en", "name_da", "topic_code"}]`, for the manual type picker.
