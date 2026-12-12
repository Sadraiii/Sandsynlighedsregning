# Topic classifier: validation (Phase 2)

Measured 2026-12-12 with `rules-2` on the 720 questions (20 exams, 2003-2025 plus two
practice exams) imported from the course files. Course text is not in this repository;
the numbers below can be reproduced locally with the import and `classify` commands.

## How labels were obtained

Official worked solutions for 11 exams cite Pitman by page ("formlen for variabelskift
side 304"), by exercise ("opgave 4.3.4") or by section ("afsnit 6.2"). Pages are mapped
to sections with `backend/dtu02405/classify/pitman_pages.json`, whose section start
pages come from the weekly reading guides and the pensum list. This gives a reference
label for 330 questions (DA and EN). The classifier was scored **without** the
solution text, so the check is independent of the citations it later uses at runtime.

These reference labels are noisy: a solution sometimes cites a page for a side
formula (for example the rule of averages on p. 41 inside a chapter 6 problem), and a
few exams number solutions by problem instead of question.

## Results

| Check | Questions | Exact section | Section among those cited | Chapter |
| --- | --- | --- | --- | --- |
| Real, before tuning (`rules-1`) | 330 | 41% | 47% | 57% |
| Real, held-out exams (2019-12, 2022-12, 2023-12), before their failures were inspected | 127 | 48% | 57% | 61% |
| Real, all 330 after tuning (in-sample) | 330 | 62% | 70% | 75% |
| Unseen 2025 exam, 12 questions labelled in the architecture review | 12 | 6 of 12 | | |
| Bundled synthetic cases (used for tuning) | 140 | 89% | 96% acceptable | 95% |

Review flag (`needs_review`): a question is flagged when confidence is below 0.35, the
top two sections are within 1.0 point, nothing matched, or the question text did not
parse cleanly. On the 330 labelled questions, 54% are left unflagged and about 85% of
those agree with the solution's citation. On the full archive, 231 of 720 questions are
flagged and 36 match no rule.

## What this means in the app

- Questions from the 11 exams with worked solutions are classified with the
  solution's own citations as strong evidence, so their labels follow the official
  solution.
- Questions without a worked solution (2005-2015, 2017, 2021, 2024, 2025) rely on the
  text rules alone: expect roughly 6 in 10 right, and check the flagged ones in the
  review queue (`GET /classify/review-queue`). A manual label is never overwritten.
- Exam statistics count each question once (DA and EN versions together) and are
  descriptive only.

## Known weaknesses

- Set-up words (dice, "ligefordelt", "normalfordelt") pull towards 1.1 and 4.1 when the
  method is elsewhere, for example conditioning on a continuous variable (6.3).
- Several English papers parse without their shared problem text; the classifier
  borrows the Danish problem text of the same question.
- Multinomial counts are filed under 2.5 (as in the approved taxonomy), while some
  solutions cite p. 155 in 3.1.
