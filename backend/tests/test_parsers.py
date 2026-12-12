from dtu02405.ingest.answers import extract_answers, parse_answer_grid, parse_old_style, parse_worked_solution
from dtu02405.ingest.exams import split_exam, validate
from dtu02405.ingest.metadata import classify, exam_label

from .conftest import EXAM_PAGES


def _pages(lines_per_page: list[list[str]]) -> list[str]:
    return ["\n".join(p) for p in lines_per_page]


def test_split_exam_keeps_problem_question_and_pages() -> None:
    qs = split_exam(_pages(EXAM_PAGES))
    assert [q.question_no for q in qs] == [1, 2, 3]
    assert [q.problem_no for q in qs] == [1, 2, 2]
    assert qs[0].page_start == 2
    assert [o.text for o in qs[0].options] == ["8/15", "1/3", "1/4", "2/15", "1/15", "Ved ikke"]
    assert "pendler" in qs[0].problem_text
    assert qs[2].problem_text == qs[1].problem_text  # shared context
    assert validate(qs, expected=3) == []


def test_validate_reports_missing_options() -> None:
    pages = _pages([["Opgave 1", "Spørgsmål 1", "tekst", "1 2", "a", "2 2", "b"]])
    issues = validate(split_exam(pages), expected=1)
    assert any("options parsed as [1, 2]" in i for i in issues)


def test_answer_grid_one_cell_per_line() -> None:
    pages = _pages([["Spørgsmål", "1", "2", "3", "Svar", "5", "2", "1"]])
    assert [(a.label_no, a.option) for a in parse_answer_grid(pages)] == [(1, 5), (2, 2), (3, 1)]


def test_old_style_with_percentages() -> None:
    pages = _pages([["Spørgsmål 7) 4 56%", "Korrekt svar er 3, procent korrekte var 93 %"]])
    got = parse_old_style(pages)
    assert (got[0].label_no, got[0].option, got[0].pct_correct) == (7, 4, 56)


def test_worked_solution_phrases() -> None:
    pages = _pages([["Problem 1", "P(A)=1/15 so answer 5 is correct.", "Problem 2",
                     "The mean is 1/2, which is the 2nd option"]])
    assert [(a.label_no, a.option) for a in parse_worked_solution(pages)] == [(1, 5), (2, 2)]
    assert [(a.label_no, a.option) for a in extract_answers(pages)] == [(1, 5), (2, 2)]


def test_classify_course_file_names() -> None:
    m = classify("02405__exercises__eks17_12_20.pdf")
    assert (m.kind, m.language, m.exam_key) == ("exam", "da", "2020-12-17")
    assert classify("exam18_8_16.pdf").language == "en"
    assert classify("kort17_12_25.pdf").kind == "answer_key"
    assert classify("losnprveks1.pdf").exam_key == "practice-2"
    assert classify("pit4_2_9.pdf").pitman_ref == "4.2.9"
    assert classify("slide6.pdf").week == 6
    assert classify("fordelinger02402.pdf").source_priority == 7
    assert exam_label("2020-12-17") == ("17 Dec 2020", "december")


def test_stacked_fraction_options_become_inline() -> None:
    pages = _pages([["Opgave 1", "Spørgsmål 1", "tekst", "1 2", "8", "15", "2 2", "1", "3", "3 2", "x", "4 2", "y",
                     "5 2", "z", "6 2", "Ved ikke"]])
    assert [o.text for o in split_exam(pages)[0].options][:2] == ["8/15", "1/3"]
