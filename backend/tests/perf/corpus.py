"""Deterministic synthetic collection shaped like the real DTU 02405 download.

The real collection (455 files, ~5,200 pages) cannot be committed, so the perf
tests build a stand-in with PyMuPDF: 20+ exam sittings in Danish and English
(30 questions each, ``Opgave``/``Spørgsmål`` resp. ``Problem``/``Question``
headers and ``k 2`` option markers, stacked fractions), short answer keys,
worked solutions, ~280 multi-page Pitman exercise solutions, 30 slide decks,
weekly lessons and HTML reading guides. Same seed -> byte-identical files.

``build_corpus(dest)`` writes the files and returns a :class:`CorpusInfo`
holding the totals and the ground truth (question texts per exam/language)
that the benchmarks use for self-retrieval checks.
"""
from __future__ import annotations

import json
import random
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import fitz

CORPUS_VERSION = 2
SEED = 2405

# (day, month, two-digit year) of the synthetic sittings; mixes Dec/May/Aug like the real archive.
SITTINGS: list[tuple[int, int, int]] = [
    (14, 12, 6), (13, 12, 7), (17, 12, 8), (16, 12, 9), (15, 12, 10), (14, 12, 11), (19, 12, 12),
    (18, 12, 13), (17, 12, 14), (16, 12, 15), (30, 5, 16), (18, 8, 16), (15, 12, 17), (14, 12, 18),
    (18, 12, 19), (17, 12, 20), (16, 12, 21), (16, 12, 22), (15, 12, 23), (13, 12, 24), (20, 5, 25),
]
QUESTIONS_PER_EXAM = 30
N_PITMAN = 280
N_SLIDES = 30
N_LESSONS = 20
N_WEEKS = 13

LINE_H = 12.5
TOP, BOTTOM = 56.0, 800.0
LINES_PER_PAGE = int((BOTTOM - TOP) / LINE_H)

# Option texts must never look like an option marker ("k 2", "42", ...): the parser would split there.
_MARKERISH = re.compile(r"^\s*[1-6]\s*(?:2|□)\s*$")

# --- vocabulary --------------------------------------------------------------------------------

DA = {
    "subjects": ["En pendler", "En studerende", "Et forsikringsselskab", "En fabrik", "Et laboratorium",
                 "En kunde", "En spiller", "Et callcenter", "En læge", "En bager", "En fisker", "Et hospital",
                 "En butik", "En maskine", "En server", "En sportsklub", "Et busselskab", "En landmand"],
    "objects": ["morgentog", "kunder", "telefonopkald", "fejl", "pakker", "terninger", "kort", "mønter",
                "patienter", "brød", "fisk", "skader", "biler", "emails", "komponenter", "kampe", "æg"],
    "verbs": ["observerer", "registrerer", "tæller", "måler", "undersøger", "modtager", "trækker", "kaster"],
    "dists": ["eksponentialfordelt", "normalfordelt", "binomialfordelt", "poissonfordelt", "geometrisk fordelt",
              "ligefordelt", "gammafordelt", "hypergeometrisk fordelt", "betafordelt"],
    "concepts": ["sandsynligheden", "middelværdien", "variansen", "standardafvigelsen", "kovariansen",
                 "korrelationen", "medianen", "fordelingsfunktionen", "tæthedsfunktionen",
                 "den betingede sandsynlighed", "den forventede ventetid", "fraktilen"],
    "conds": ["givet at", "under antagelse af at", "når det oplyses at", "hvis vi ved at"],
    "fill": ["uafhængige", "stokastiske variable", "hændelser", "på hinanden følgende", "i gennemsnit",
             "pr. time", "pr. dag", "med tilbagelægning", "uden tilbagelægning", "simultan fordeling",
             "marginal fordeling", "centrale grænseværdisætning", "Markov ulighed", "Chebyshev ulighed",
             "Bayes formel", "loven om total sandsynlighed", "indikatorvariable", "foldning"],
    "ask": ["Hvad er", "Find", "Bestem", "Angiv", "Beregn"],
    "dontknow": "Ved ikke",
    "problem": "Opgave", "question": "Spørgsmål",
    "cont": "Fortsæt på side {n}", "end": "Slut på opgavesættet.",
    "cover": ["Skriftlig prøve, {date}", "Kursus 02405 Sandsynlighedsregning", "Varighed: 4 timer",
              "Alle hjælpemidler tilladt", "Opgavesættet består af 30 spørgsmål af multiple choice typen."],
}
EN = {
    "subjects": ["A commuter", "A student", "An insurance company", "A factory", "A laboratory", "A customer",
                 "A player", "A call centre", "A doctor", "A baker", "A fisherman", "A hospital", "A shop",
                 "A machine", "A server", "A sports club", "A bus company", "A farmer"],
    "objects": ["morning trains", "customers", "phone calls", "defects", "parcels", "dice", "cards", "coins",
                "patients", "loaves", "fish", "claims", "cars", "emails", "components", "matches", "eggs"],
    "verbs": ["observes", "records", "counts", "measures", "examines", "receives", "draws", "tosses"],
    "dists": ["exponentially distributed", "normally distributed", "binomially distributed",
              "Poisson distributed", "geometrically distributed", "uniformly distributed", "gamma distributed",
              "hypergeometrically distributed", "beta distributed"],
    "concepts": ["the probability", "the mean", "the variance", "the standard deviation", "the covariance",
                 "the correlation", "the median", "the distribution function", "the density",
                 "the conditional probability", "the expected waiting time", "the quantile"],
    "conds": ["given that", "assuming that", "when it is known that", "if we know that"],
    "fill": ["independent", "random variables", "events", "consecutive", "on average", "per hour", "per day",
             "with replacement", "without replacement", "joint distribution", "marginal distribution",
             "central limit theorem", "Markov inequality", "Chebyshev inequality", "Bayes' rule",
             "law of total probability", "indicator variables", "convolution"],
    "ask": ["What is", "Find", "Determine", "State", "Compute"],
    "dontknow": "Do not know",
    "problem": "Problem", "question": "Question",
    "cont": "Continue on page {n}", "end": "End of exam.",
    "cover": ["Written examination, {date}", "Course 02405 Probability", "Duration: 4 hours",
              "All aids permitted", "The exam consists of 30 multiple choice questions."],
}
FORMULAS = ["P(A|B) = P(A ∩ B)/P(B)", "E(X) = Σ x P(X=x)", "Var(X) = E(X²) − E(X)²", "f(x) = λ e^(−λx)",
            "P(X ≤ x) = 1 − e^(−λx)", "Cov(X,Y) = E(XY) − E(X)E(Y)", "Φ((x−μ)/σ)", "(n choose k) p^k (1−p)^(n−k)",
            "λ^k e^(−λ)/k!", "Γ(r, λ)", "∫ f(x) dx = 1", "ρ = Cov(X,Y)/(σX σY)"]


def _frac(rng: random.Random) -> tuple[int, int]:
    while True:
        a, b = rng.randint(1, 19), rng.randint(2, 97)
        if a < b and not _MARKERISH.match(str(a)) and not _MARKERISH.match(str(b)):
            return a, b


def _number(rng: random.Random) -> str:
    while True:
        s = rng.choice([f"0.{rng.randint(1000, 9999)}", f"{rng.uniform(0.5, 99):.3f}", str(rng.randint(100, 9999))])
        if not _MARKERISH.match(s):
            return s


def _sentence(rng: random.Random, v: dict) -> str:
    a, b = _frac(rng)
    pick = rng.randrange(5)
    if pick == 0:
        return (f"{rng.choice(v['subjects'])} {rng.choice(v['verbs'])} {rng.randint(3, 400)} "
                f"{rng.choice(v['objects'])} {rng.choice(v['fill'])}.")
    if pick == 1:
        return (f"{rng.choice(v['objects']).capitalize()} er {rng.choice(v['dists'])} med parameter "
                f"{_number(rng)}." if v is DA else
                f"The {rng.choice(v['objects'])} are {rng.choice(v['dists'])} with parameter {_number(rng)}.")
    if pick == 2:
        return (f"Der er en sandsynlighed på {a}/{b} for {rng.choice(v['fill'])} {rng.choice(v['objects'])}."
                if v is DA else
                f"There is a probability of {a}/{b} of {rng.choice(v['fill'])} {rng.choice(v['objects'])}.")
    if pick == 3:
        return (f"Vi antager at {rng.choice(v['fill'])} og {rng.choice(v['fill'])} gælder for "
                f"{rng.choice(v['objects'])}." if v is DA else
                f"We assume {rng.choice(v['fill'])} and {rng.choice(v['fill'])} hold for the "
                f"{rng.choice(v['objects'])}.")
    return (f"{rng.choice(v['conds']).capitalize()} {rng.choice(v['objects'])} {rng.choice(v['fill'])} "
            f"er {_number(rng)}." if v is DA else
            f"{rng.choice(v['conds']).capitalize()} the {rng.choice(v['objects'])} {rng.choice(v['fill'])} "
            f"is {_number(rng)}.")


def _wrap(text: str, width: int = 88) -> list[str]:
    out, line = [], ""
    for w in text.split():
        if line and len(line) + 1 + len(w) > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    if line:
        out.append(line)
    return out


@dataclass
class GenQuestion:
    question_no: int
    problem_no: int
    problem_text: str
    stem_text: str
    options: list[str]


@dataclass
class CorpusInfo:
    root: Path
    documents: int = 0
    pages: int = 0
    exams: int = 0
    questions: int = 0
    answers: int = 0
    seconds: float = 0.0
    by_kind: dict[str, int] = field(default_factory=dict)
    # "<exam_date>/<lang>" -> generated questions (ground truth for self-retrieval).
    truth: dict[str, list[GenQuestion]] = field(default_factory=dict)


class _Writer:
    def __init__(self, root: Path, info: CorpusInfo) -> None:
        self.root, self.info = root, info

    def pdf(self, name: str, pages: list[list[str]], kind: str) -> None:
        doc = fitz.open()
        for lines in pages:
            page = doc.new_page()
            if lines:
                page.insert_text((56, TOP), "\n".join(lines), fontsize=9.5, lineheight=LINE_H / 9.5)
        doc.save(self.root / name, garbage=0, deflate=True, no_new_id=True)
        doc.close()
        self._count(kind, len(pages))

    def html(self, name: str, body: str, kind: str) -> None:
        (self.root / name).write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
        self._count(kind, 1)

    def _count(self, kind: str, pages: int) -> None:
        self.info.documents += 1
        self.info.pages += pages
        self.info.by_kind[kind] = self.info.by_kind.get(kind, 0) + 1


def _gen_questions(rng: random.Random, v: dict) -> list[GenQuestion]:
    qs: list[GenQuestion] = []
    problem_no = 0
    while len(qs) < QUESTIONS_PER_EXAM:
        problem_no += 1
        n_q = min(rng.choice([1, 1, 1, 2, 2, 3]), QUESTIONS_PER_EXAM - len(qs))
        # Real problems run from one line to most of a page; pasted questions are 300-1500 chars.
        problem = " ".join(_sentence(rng, v) for _ in range(rng.randint(2, 16)))
        for _ in range(n_q):
            ask = (f"{rng.choice(v['ask'])} {rng.choice(v['concepts'])} {rng.choice(v['conds'])} "
                   f"{rng.choice(v['objects'])} {rng.choice(v['fill'])}?")
            stem = ask + ("" if rng.random() < 0.5 else " " + _sentence(rng, v))
            opts: list[str] = []
            style = rng.randrange(3)
            for _k in range(5):
                if style == 0:
                    a, b = _frac(rng)
                    opts.append(f"{a}\n{b}")           # stacked fraction, parser joins as a/b
                elif style == 1:
                    opts.append(_number(rng))
                else:
                    opts.append(f"{rng.choice(FORMULAS)} = {_number(rng)}")
            opts.append(v["dontknow"])
            qs.append(GenQuestion(len(qs) + 1, problem_no, problem, stem, opts))
    return qs


def _exam_pages(qs: list[GenQuestion], v: dict, date_text: str) -> list[list[str]]:
    pages: list[list[str]] = [[c.format(date=date_text) for c in v["cover"]] + [v["cont"].format(n=2)]]
    cur: list[str] = []
    last_problem = 0
    for q in qs:
        block: list[str] = []
        if q.problem_no != last_problem:
            block += [f"{v['problem']} {q.problem_no}"] + _wrap(q.problem_text)
            last_problem = q.problem_no
        block += [f"{v['question']} {q.question_no}"] + _wrap(q.stem_text)
        for k, opt in enumerate(q.options, start=1):
            block += [f"{k} 2"] + opt.split("\n")
        if len(cur) + len(block) > LINES_PER_PAGE - 2:
            pages.append(cur + [v["cont"].format(n=len(pages) + 2)])
            cur = []
        cur += block
    pages.append(cur + [v["end"]])
    return pages


def _exercise_pages(rng: random.Random, n_pages: int, title: str) -> list[list[str]]:
    pages = []
    for p in range(n_pages):
        v = DA if rng.random() < 0.3 else EN
        lines = [title] if p == 0 else []
        while len(lines) < rng.randint(25, LINES_PER_PAGE - 4):
            if rng.random() < 0.25:
                lines.append(rng.choice(FORMULAS))
            else:
                lines += _wrap(" ".join(_sentence(rng, v) for _ in range(rng.randint(1, 3))))
        lines.append(str(p + 1))
        pages.append(lines[:LINES_PER_PAGE])
    return pages


def build_corpus(dest: Path, seed: int = SEED) -> CorpusInfo:
    """Write the synthetic collection into ``dest`` (created if needed)."""
    t0 = time.perf_counter()
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    info = CorpusInfo(root=dest)
    w = _Writer(dest, info)

    for d, m, y in SITTINGS:
        key = f"20{y:02d}-{m:02d}-{d:02d}"
        answers = [rng.randint(1, 5) for _ in range(QUESTIONS_PER_EXAM)]
        for lang, v, prefix in (("da", DA, "eks"), ("en", EN, "exam")):
            qs = _gen_questions(rng, v)
            info.truth[f"{key}/{lang}"] = qs
            w.pdf(f"{prefix}{d}_{m}_{y:02d}.pdf", _exam_pages(qs, v, f"{d}/{m} 20{y:02d}"), "exam")
            info.questions += len(qs)
        info.exams += 1
        # Short key: two grid blocks of 15, written row-wise.
        key_lines = [f"Eksamen {d}/{m} 20{y:02d}"]
        for start in (0, 15):
            key_lines.append("Spørgsmål " + " ".join(str(i + 1) for i in range(start, start + 15)))
            key_lines.append("Svar " + " ".join(str(a) for a in answers[start : start + 15]))
        w.pdf(f"kort{d}_{m}_{y:02d}.pdf", [key_lines], "answer_key")
        # Worked solution: one "Question N" section per question with an answer phrase.
        sol_lines: list[str] = []
        for i, a in enumerate(answers, start=1):
            sol_lines += [f"Question {i}"] + _wrap(" ".join(_sentence(rng, EN) for _ in range(rng.randint(2, 7))))
            sol_lines += [rng.choice(FORMULAS), f"Answer {a} is correct."]
        sol_pages = [sol_lines[i : i + LINES_PER_PAGE - 1] for i in range(0, len(sol_lines), LINES_PER_PAGE - 1)]
        w.pdf(f"losn{d}_{m}_{y:02d}.pdf", sol_pages, "exam_solution")
        info.answers += QUESTIONS_PER_EXAM

    # Pitman exercise solutions: unique (chapter, section, exercise) triples, 2-14 pages.
    refs = sorted({(c, s, e) for c in range(1, 7) for s in range(1, 7) for e in range(1, 31)})
    for c, s, e in rng.sample(refs, N_PITMAN):
        w.pdf(f"pit{c}_{s}_{e}.pdf", _exercise_pages(rng, rng.randint(3, 16), f"Pitman {c}.{s}.{e}"),
              "exercise_solution")
    for n in range(1, N_SLIDES + 1):
        w.pdf(f"slide{n}.pdf", _exercise_pages(rng, rng.randint(30, 60), f"Lecture {n}"), "slides")
    for n in range(1, N_LESSONS + 1):
        w.pdf(f"lesson{n}.pdf", _exercise_pages(rng, rng.randint(5, 14), f"Lektion {n}"), "lesson")
        w.pdf(f"solles{n}.pdf", _exercise_pages(rng, rng.randint(5, 14), f"Løsning lektion {n}"),
              "lesson_solution")
    for n in range(1, N_WEEKS + 1):
        body = "".join(f"<p>{_sentence(rng, DA)}</p>" for _ in range(rng.randint(8, 25)))
        w.html(f"uge{n}.laesevejledning.html", f"<h1>Uge {n}</h1>{body}", "newsletter")
        body = "".join(f"<li>{_sentence(rng, EN)}</li>" for _ in range(rng.randint(8, 25)))
        w.html(f"multiple-{n}.html", f"<h1>Quiz {n}</h1><ul>{body}</ul>", "quiz_solution")

    info.seconds = time.perf_counter() - t0
    return info


def summary(info: CorpusInfo) -> dict:
    d = asdict(info)
    d.pop("truth")
    d["root"] = str(info.root)
    return d


if __name__ == "__main__":  # python -m tests.perf.corpus <dest>
    import sys

    out = build_corpus(Path(sys.argv[1] if len(sys.argv) > 1 else "perf-corpus"))
    print(json.dumps(summary(out), indent=2))
