"""DTU 02405 exam scoring: +5 for a correct answer, -1 for a wrong one, 0 for "ved ikke"."""
from __future__ import annotations

DONT_KNOW = 6
CORRECT_POINTS = 5
WRONG_POINTS = -1
EXAM_QUESTIONS = 30
EXAM_MAX_SCORE = EXAM_QUESTIONS * CORRECT_POINTS


def score(chosen: int | None, correct: int | None) -> int:
    """Points for one answer. Unanswered counts as "ved ikke".

    When there is no agreed official answer the question cannot be scored and
    gives 0; callers should report it as unscored rather than wrong.
    """
    if chosen is None or chosen == DONT_KNOW or correct is None:
        return 0
    return CORRECT_POINTS if chosen == correct else WRONG_POINTS


def is_correct(chosen: int | None, correct: int | None) -> bool | None:
    """True/False, or None when the answer cannot be judged (no key) or was "ved ikke"."""
    if correct is None or chosen is None or chosen == DONT_KNOW:
        return None
    return chosen == correct
