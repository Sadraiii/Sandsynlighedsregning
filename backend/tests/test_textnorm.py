from dtu02405.textnorm import fix_pdf_artifacts, for_search


def test_ring_accent_before_and_after_base_letter() -> None:
    assert fix_pdf_artifacts("p˚a") == "på"
    assert fix_pdf_artifacts("pa˚") == "på"
    assert fix_pdf_artifacts("˚Ar") == "År"


def test_ligature_and_hyphenation() -> None:
    assert fix_pdf_artifacts("ﬁnde") == "finde"
    assert fix_pdf_artifacts("sandsyn-\nlighed") == "sandsynlighed"


def test_for_search_is_single_line() -> None:
    assert for_search("en  sandsynlighed\np˚a\t1") == "en sandsynlighed på 1"
