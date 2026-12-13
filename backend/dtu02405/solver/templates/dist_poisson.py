"""P(X = k), P(X >= k), ... for X ~ Poisson(mu), incl. the Poisson approximation to the binomial
(Pitman 2.4, 3.5).

Also holds the text helpers shared by the distribution templates of chapters 2-5
(normalised text with a map back to the pasted text, parameter hits, the asked event,
the asked moment, unused numbers in the question).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import find_quantities, normalise

PITMAN_2_4 = Ref("Pitman section 2.4, Poisson approximation")
PITMAN_3_5 = Ref("Pitman section 3.5, The Poisson distribution")

# ================================================================ shared helpers

NUM = r"\d+(?:[.,]\d+)?(?:\s?/\s?\d+(?:[.,]\d+)?)?"
SNUM = rf"-?\s?{NUM}"
_ABBREV = {"pr", "nr", "ca", "fx", "dvs", "evt", "bl.a", "mht", "jf", "no", "vs", "e.g", "i.e", "etc"}
_LABEL_WORDS = {"sporgsmal", "opgave", "question", "problem", "spm", "side", "page", "delopgave"}


def to_value(s: str) -> sp.Expr:
    """Exact SymPy value of a number as written: '0,25', '1/5', '-2', '2.5'."""
    s = s.replace(" ", "").replace(",", ".")
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "/" in s:
        a, b = s.split("/")
        v = sp.Rational(a) / sp.Rational(b)
    else:
        v = sp.Rational(s)
    return -v if neg else v


def nmap(text: str) -> tuple[str, list[int]]:
    """Normalised text (as ``normalise``, but superscript 2 -> '^2') and, per character, its index in ``text``."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = True
    for i, ch in enumerate(text):
        c = ch.lower()
        if c == "²":
            rep = "^2"
        elif c == "³":
            rep = "^3"
        elif c in "æ":
            rep = "ae"
        elif c == "ø":
            rep = "o"
        elif c == "å":
            rep = "a"
        elif c in "−–—":
            rep = "-"
        elif c.isspace():
            rep = " "
        else:
            rep = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
        for r in rep:
            if r == " ":
                if prev_space:
                    continue
                prev_space = True
            else:
                prev_space = False
            out.append(r)
            idx.append(i)
    return "".join(out), idx


@dataclass(frozen=True)
class Hit:
    """A regex hit on the normalised text: the numbers it read, the exact pasted quote, its normalised span."""
    values: tuple[sp.Expr, ...]
    quote: str
    span: tuple[int, int]
    kind: str = ""


class Doc:
    def __init__(self, text: str):
        self.text = text
        self.n, self.idx = nmap(text)

    def quote(self, a: int, b: int) -> str:
        if a >= b:
            return ""
        return self.text[self.idx[a]: self.idx[b - 1] + 1]

    def hits(self, patterns: list[str], kind: str = "", span: tuple[int, int] | None = None,
             exclude: list[tuple[int, int]] = ()) -> list[Hit]:
        """Hits of ``patterns`` (numbers in groups; group named 'skip' ignored), no two overlapping."""
        a, b = span or (0, len(self.n))
        out: list[Hit] = []
        for p in patterns:
            for m in re.finditer(p, self.n[:b]):
                if m.start() < a or overlaps(m.span(), exclude) or overlaps(m.span(), [h.span for h in out]):
                    continue
                try:
                    vals = tuple(to_value(g) for g in m.groups() if g is not None and re.fullmatch(SNUM, g))
                except (ValueError, TypeError, ZeroDivisionError):
                    continue
                out.append(Hit(vals, self.quote(*m.span()).strip(), m.span(), kind))
        return out

    def any(self, patterns: list[str], span: tuple[int, int] | None = None,
            exclude: list[tuple[int, int]] = ()) -> re.Match | None:
        a, b = span or (0, len(self.n))
        for p in patterns:
            for m in re.finditer(p, self.n[:b]):
                if m.start() >= a and not overlaps(m.span(), exclude):
                    return m
        return None

    def question_span(self) -> tuple[int, int]:
        """Normalised span of the asking sentence: the last one with '?', else the last sentence."""
        s = self.n
        cuts = [0]
        for m in re.finditer(r"[.?!;](?=\s|$)", s):
            if m.group() == ".":
                word = re.search(r"(\S+)$", s[:m.start()])
                w = word.group(1).lower() if word else ""
                if re.fullmatch(r"\d+", w) or w.strip("(") in _ABBREV:
                    continue
            cuts.append(m.end())
        spans = [(cuts[i], cuts[i + 1] if i + 1 < len(cuts) else len(s)) for i in range(len(cuts))]
        spans = [(x, y) for x, y in spans if s[x:y].strip(" .;!")]
        if not spans:
            return 0, len(s)
        for x, y in reversed(spans):
            if "?" in s[x:y]:
                return x, y
        return spans[-1]

    def leftover_numbers(self, span: tuple[int, int], used: list[tuple[int, int]]) -> list[str]:
        """Numbers inside ``span`` (normalised) that no hit in ``used`` covers (labels like 'Spørgsmål 3' skipped)."""
        n = self.n
        out = []
        sub = re.sub(r"\{[^{}]*\}", lambda m: " " * len(m.group()), n)  # {0,1,2,...} support sets
        for q in find_quantities(sub):
            if not (span[0] <= q.start < span[1]) or overlaps((q.start, q.end), used):
                continue
            before = n[max(0, q.start - 20):q.start].split()
            if before and before[-1].strip("(.:") in _LABEL_WORDS:
                continue
            out.append(self.quote(q.start, q.end))
        return out


def overlaps(s: tuple[int, int], spans) -> bool:
    return any(not (s[1] <= a or s[0] >= b) for a, b in spans)


def two_args(content: str) -> tuple[sp.Expr, sp.Expr] | None:
    """Split 'a, b' / 'a; b' / 'a,b' into two exact numbers; None when the split is ambiguous
    (Danish decimal comma, e.g. '0,5,2')."""
    c = content.strip()
    if ";" in c:
        parts = c.split(";")
    elif ", " in c:
        parts = c.split(", ")
    elif c.count(",") == 1:
        parts = c.split(",")
    else:
        return None
    if len(parts) != 2:
        return None
    parts = [p.strip() for p in parts]
    if not all(re.fullmatch(SNUM, p) for p in parts):
        return None
    try:
        return to_value(parts[0]), to_value(parts[1])
    except (ValueError, TypeError, ZeroDivisionError):
        return None


# ---------------------------------------------------------------- the asked event


@dataclass(frozen=True)
class Event:
    lo: sp.Expr | None
    lo_inc: bool
    hi: sp.Expr | None
    hi_inc: bool
    quote: str
    spans: tuple[tuple[int, int], ...]
    words_between: bool = False   # 'mellem a og b': endpoints included or not is unclear for discrete X


_REL = r"(<=|>=|≤|≥|=<|=>|<|>|=)"
_VAR = r"[a-z](?:_?\d+|\^\*)?(?:\s?\+\s?\.\.\.\s?\+\s?[a-z]_?[a-z0-9]+)?"
WORD_RELS: list[tuple[str, str]] = [  # order matters: longer phrases first
    ("le", r"ikke mere end|ikke flere end|ikke over|ikke storre end|no more than|not more than|hojst|hoejst|"
           r"at most|hoyst|inden for|indenfor|within|hojest"),
    ("ge", r"ikke mindre end|ikke faerre end|ikke under|no fewer than|not less than|no less than|not fewer than|"
           r"mindst|i det mindste|at least"),
    ("gt", r"mere end|flere end|storre end|laengere end|over|more than|greater than|larger than|longer than|"
           r"exceeds|exceed|overstiger|overskrider|above|hojere end|tungere end|senere end|taller than|heavier than|"
           r"higher than|later than"),
    ("lt", r"mindre end|faerre end|kortere end|lavere end|lettere end|tidligere end|under|less than|fewer than|"
           r"smaller than|shorter than|below|lower than|lighter than|earlier than"),
    ("eq", r"praecis|praecist|netop|eksakt|exactly|lig med|equal to"),
]


def _rel_bounds(rel: str, v: sp.Expr):
    r = {"<=": "le", "≤": "le", "=<": "le", ">=": "ge", "≥": "ge", "=>": "ge", "<": "lt", ">": "gt",
         "=": "eq"}.get(rel, rel)
    return {"le": (None, False, v, True), "lt": (None, False, v, False), "ge": (v, True, None, False),
            "gt": (v, False, None, False), "eq": (v, True, v, True)}[r]


def _flip(rel: str) -> str:
    return {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "≤": "≥", "≥": "≤", "=<": "=>", "=>": "=<"}.get(rel, rel)


def events(doc: Doc, span: tuple[int, int], exclude: list[tuple[int, int]] = ()) -> list[Event]:
    """The asked events in ``span``: P(X > a), P(a < X <= b), 'mindst k', 'mellem a og b', ...

    Two one-sided events (one lower, one upper bound) are merged into one interval."""
    n = doc.n
    a0, b0 = span
    taken = list(exclude)
    found: list[Event] = []

    def add(m: re.Match, lo, lo_inc, hi, hi_inc, between=False):
        taken.append(m.span())
        found.append(Event(lo, lo_inc, hi, hi_inc, doc.quote(*m.span()).strip(), (m.span(),), between))

    def it(p):
        for m in re.finditer(p, n[:b0]):
            if m.start() >= a0 and not overlaps(m.span(), taken):
                yield m

    for m in it(rf"p\s?\(\s?({SNUM})\s?(<=|<|≤|=<)\s?{_VAR}\s?(<=|<|≤|=<)\s?({SNUM})\s?\)"):
        add(m, to_value(m.group(1)), m.group(2) != "<", to_value(m.group(4)), m.group(3) != "<")
    for m in it(rf"p\s?\(\s?{_VAR}\s?{_REL}\s?({SNUM})\s?\)"):
        add(m, *_rel_bounds(m.group(1), to_value(m.group(2))))
    for m in it(rf"p\s?\(\s?({SNUM})\s?{_REL}\s?{_VAR}\s?\)"):
        add(m, *_rel_bounds(_flip(m.group(2)), to_value(m.group(1))))
    for m in it(rf"\b(?:mellem|between)\s({SNUM})\s(?:og|and)\s({SNUM})"):
        lo, hi = to_value(m.group(1)), to_value(m.group(2))
        add(m, min(lo, hi), True, max(lo, hi), True, between=True)
    for rel, alts in WORD_RELS:
        for m in it(rf"\b(?:{alts})\s({SNUM})(?![\d.,]*\s?(?:%|procent))"):
            add(m, *_rel_bounds(rel, to_value(m.group(1))))
    if len(found) == 2:
        x, y = found
        if x.hi is None and y.lo is None and x.lo is not None and y.hi is not None:
            pass
        elif y.hi is None and x.lo is None and y.lo is not None and x.hi is not None:
            x, y = y, x
        else:
            return found
        quote = doc.quote(min(x.spans[0][0], y.spans[0][0]), max(x.spans[0][1], y.spans[0][1])).strip()
        return [Event(x.lo, x.lo_inc, y.hi, y.hi_inc, quote, x.spans + y.spans)]
    return found


LO_MEANING = {True: "lower end of the asked event, included (X >= a)",
              False: "lower end of the asked event, excluded (X > a)"}
HI_MEANING = {True: "upper end of the asked event, included (X <= b)",
              False: "upper end of the asked event, excluded (X < b)"}
EQ_MEANING = "asked value (X = k)"


def event_givens(ev: Event) -> list[Given]:
    if ev.lo is not None and ev.hi is not None and ev.lo == ev.hi and ev.lo_inc and ev.hi_inc:
        return [Given("k", ev.lo, EQ_MEANING, ev.quote)]
    out = []
    if ev.lo is not None:
        out.append(Given("a", ev.lo, LO_MEANING[ev.lo_inc], ev.quote))
    if ev.hi is not None:
        out.append(Given("b", ev.hi, HI_MEANING[ev.hi_inc], ev.quote))
    return out


def event_of(g: dict[str, Given]):
    """(lo, lo_inc, hi, hi_inc) back from the givens written by ``event_givens``."""
    if "k" in g and g["k"].meaning == EQ_MEANING:
        return g["k"].value, True, g["k"].value, True
    lo = g["a"].value if "a" in g else None
    lo_inc = "a" in g and g["a"].meaning == LO_MEANING[True]
    hi = g["b"].value if "b" in g else None
    hi_inc = "b" in g and g["b"].meaning == HI_MEANING[True]
    return lo, lo_inc, hi, hi_inc


def event_latex(var: str, lo, lo_inc, hi, hi_inc) -> str:
    L = sp.latex
    le, ge = r"\le", r"\ge"
    if lo is not None and hi is not None and lo == hi:
        return f"{var} = {L(lo)}"
    if lo is not None and hi is not None:
        return f"{L(lo)} {le if lo_inc else '<'} {var} {le if hi_inc else '<'} {L(hi)}"
    if lo is not None:
        return f"{var} {ge if lo_inc else '>'} {L(lo)}"
    return f"{var} {le if hi_inc else '<'} {L(hi)}"


def int_range(lo, lo_inc, hi, hi_inc, start: int = 0) -> tuple[int, int | None]:
    """Integers in the event as (first, last); last None = unbounded."""
    first = start if lo is None else int(sp.ceiling(lo) if lo_inc else sp.floor(lo) + 1)
    first = max(first, start)
    last = None if hi is None else int(sp.floor(hi) if hi_inc else sp.ceiling(hi) - 1)
    return first, last


def is_int(v) -> bool:
    return v is None or (v.is_number and v == sp.floor(v))


# ---------------------------------------------------------------- the asked moment

MOMENT_CUES: dict[str, list[str]] = {
    "E": [r"\b(?:middelvaerdi(?:en)?|middelventetid(?:en)?|forventede vaerdi|forventet vaerdi|"
          r"forventningsvaerdi(?:en)?|forventning(?:en)?|expected value|expectation|mean)\b(?!\s?(?:er|is|=|pa|of|af)?\s?-?\d)",
          r"\be\s?[\(\[]"],
    "Var": [r"\b(?:varians(?:en)?|variance)\b(?!\s?(?:er|is|=|pa|of|af)?\s?\d)", r"\b(?:var|v)\s?[\(\[]"],
    "SD": [r"\b(?:spredning(?:en)?|standardafvigelse(?:n)?|standard deviation)\b(?!\s?(?:er|is|=|pa|of|af)?\s?\d)",
           r"\bsd\s?[\(\[]"],
}
MOMENT_MEANING = {"E": "asked quantity: the expectation E", "Var": "asked quantity: the variance Var",
                  "SD": "asked quantity: the standard deviation SD"}
MEANING_MOMENT = {v: k for k, v in MOMENT_MEANING.items()}


def moments_asked(doc: Doc, span, exclude=()) -> list[tuple[str, Hit]]:
    out = []
    for key, pats in MOMENT_CUES.items():
        m = doc.any(pats, span, list(exclude))
        if m:
            out.append((key, Hit((), doc.quote(*m.span()).strip(), m.span())))
    return out


def asked_given(key: str, hit: Hit) -> Given:
    return Given("asked", None, MOMENT_MEANING[key], hit.quote, Origin.METHOD_TEMPLATE)


def resolve_asked(doc: Doc, ex: Extraction, span, exclude, discrete: bool, moments=("E", "Var", "SD"),
                  int_bounds: bool = False) -> tuple[Event | None, tuple[str, Hit] | None]:
    """Exactly one asked event or one asked moment; otherwise a note on ``ex``."""
    evs = events(doc, span, exclude)
    ms = [m for m in moments_asked(doc, span, [s for e in evs for s in e.spans] + list(exclude))
          if m[0] in moments]
    if len(evs) + len(ms) != 1:
        what = [e.quote for e in evs] + [m[1].quote for m in ms]
        ex.notes.append(f"Found {len(what)} asked targets in the question ({'; '.join(what) or 'none'}); "
                        "expected exactly one event such as 'P(X > 3)' / 'mindst 2'"
                        + (f" or one of {', '.join(moments)}" if moments else "") + ". Read the target from the text.")
        return None, None
    if ms:
        return None, ms[0]
    ev = evs[0]
    if discrete and ev.words_between:
        ex.notes.append(f"'{ev.quote}': for a discrete variable it is unclear whether the endpoints are included. "
                        "Decide from the text and write it as P(a <= X <= b).")
        return None, None
    if int_bounds and not (is_int(ev.lo) and is_int(ev.hi)):
        ex.notes.append(f"'{ev.quote}': the bounds of the event should be whole numbers for this variable.")
        return None, None
    if not discrete and ev.lo is not None and ev.lo == ev.hi:
        ex.notes.append(f"'{ev.quote}': P(X = a) is 0 for a continuous variable; check what is asked.")
        return None, None
    return ev, None


def check_leftover(doc: Doc, ex: Extraction, span, used) -> bool:
    left = doc.leftover_numbers(span, list(used))
    if left:
        ex.notes.append(f"The question sentence contains numbers that were not used ({', '.join(left)}); "
                        "it may ask about a different interval, a sum, or a condition. Check the text.")
        return False
    return True


# ================================================================ Poisson template

POISSON_CUE = [r"\bpoisson"]
_PARAM_WORDS = (r"(?:parameter(?:en)?|middelvaerdi(?:en)?|mean|rate|intensitet(?:en)?|intensity|"
                r"λ|lambda|μ|mu)")
POISSON_PARAMS = [
    rf"poisson\w*\s?\(\s?(?:(?:λ|lambda|μ|mu)\s?=\s?)?({NUM})\s?\)",
    rf"poisson\w*(?:\s(?:fordelt|distributed|distribution|variabel|random variable))?\s(?:med|with)\s"
    rf"(?:en\s|a\s)?{_PARAM_WORDS}(?:\s?(?:λ|μ|lambda|mu))?\s?(?:=|er|is|pa|of|lig med)?\s?({NUM})",
    rf"(?<![a-z])(?:λ|μ|lambda|mu)\s?=\s?({NUM})",
    rf"\b(?:i gennemsnit|on average|middelvaerdi(?:en)?|mean|forventet antal|forventede antal|"
    rf"expected number(?: of \w+)?)\s?(?:er|is|=|pa|of|lig med)?\s?({NUM})",
]
APPROX_CUE = [r"approks|approxim|tilnaerm"]
_PER_UNIT = r"^\s?\S*\s?\S*\s?(?:per|pr\.?|om|i|an|a|every|each|/)\s?(?:time|timen|minut|minuttet|dag|dagen|doegn|dogn|uge|ugen|maned|ar|aret|sekund|hour|minute|day|week|month|year|second|h\b|min\b)"
_TIME_WORDS = r"\b(?:timer|minutter|dage|uger|maneder|hours|minutes|days|weeks|months|years|halv|half|kvarter|quarter|interval)\b"


def poisson_pmf(mu, j):
    return sp.exp(-mu) * mu**j / sp.factorial(j)


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(X \in \text{asked set})",
                    asked_meaning="probability for a Poisson count X")
    qs = doc.question_span()
    has_cue = doc.any(POISSON_CUE) is not None
    pats = POISSON_PARAMS if has_cue else POISSON_PARAMS[2:3]
    params = doc.hits(pats, "mu")
    if not has_cue:
        params = [h for h in params if doc.any(APPROX_CUE)]
    approx: list[Hit] = []
    if doc.any(APPROX_CUE) or not params:
        nh = doc.hits([r"\bn\s?=\s?(\d+)\b"], "n")
        ph = doc.hits([rf"\bp\s?=\s?({NUM})"], "p")
        bh = []
        for m in re.finditer(r"binomial\w*\s?\(([^()]*)\)", doc.n):
            ab = two_args(m.group(1))
            if ab:
                bh.append(Hit(ab, doc.quote(*m.span()), m.span(), "bin"))
        if len(nh) == 1 and len(ph) == 1 and not bh:
            approx = [nh[0], ph[0]]
        elif len(bh) == 1 and not nh and not ph:
            approx = [Hit((bh[0].values[0],), bh[0].quote, bh[0].span, "n"),
                      Hit((bh[0].values[1],), bh[0].quote, bh[0].span, "p")]
    mus = {h.values[0] for h in params}
    if approx and params:
        ex.notes.append("Found both a Poisson parameter and binomial n, p; decide which one the question uses.")
        return ex
    if not approx and len(mus) != 1:
        ex.notes.append(f"Found {len(mus)} candidate Poisson parameters "
                        f"({', '.join(h.quote for h in params) or 'none'}); read the mean mu (= lambda) from the "
                        "text. A rate per time unit must be multiplied by the length of the interval asked about.")
        return ex
    used = [h.span for h in params + approx]
    ev, mom = resolve_asked(doc, ex, qs, used, discrete=True, int_bounds=True)
    if ev is None and mom is None:
        return ex
    if ev is not None and (ev.lo is not None and ev.lo < 0 or ev.hi is not None and ev.hi < 0):
        ex.notes.append(f"'{ev.quote}': a Poisson count is never negative; check the event.")
        return ex
    used += list(ev.spans) if ev else [mom[1].span]
    if not check_leftover(doc, ex, qs, used):
        return ex
    if params:
        h = params[0]
        after = doc.n[h.span[1]:h.span[1] + 30]
        if re.search(_PER_UNIT, after) and re.search(_TIME_WORDS, doc.n[qs[0]:qs[1]]):
            ex.notes.append(f"'{h.quote}' is a rate per time unit and the question names a time interval; "
                            "multiply the rate by the interval length to get mu, then use this method.")
            return ex
        ex.givens = [Given("mu", h.values[0], "Poisson parameter (mean number of occurrences)", h.quote)]
    else:
        n, p = approx[0].values[0], approx[1].values[0]
        if not (n == int(n) and n > 0 and 0 < p < 1):
            ex.notes.append("Read n and p for the Poisson approximation, but they are not a count and a probability.")
            return ex
        ex.givens = [Given("n", n, "number of independent trials (binomial n)", approx[0].quote),
                     Given("p", p, "success probability per trial (binomial p)", approx[1].quote)]
        ex.notes.append("Poisson approximation to binomial(n, p): good when n is large and p small; "
                        "the result is approximate.")
    if mom:
        ex.givens.append(asked_given(*mom))
        ex.asked = {"E": "E(X)", "Var": r"\mathrm{Var}(X)", "SD": r"\mathrm{SD}(X)"}[mom[0]]
        ex.asked_meaning = MOMENT_MEANING[mom[0]].split(": ")[1] + " of the Poisson count X"
    else:
        ex.givens += event_givens(ev)
        ex.asked = f"P({event_latex('X', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
        ex.asked_meaning = f"probability of the asked event '{ev.quote}' for the Poisson count X"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    steps: list[Step] = []
    if "mu" in g:
        mu = g["mu"].value
        steps.append(Step("Name the variable: X = number of occurrences, X ~ Poisson(mu).",
                          rf"X \sim \text{{Poisson}}({L(mu)})", origin=Origin.METHOD_TEMPLATE))
    else:
        n, p = g["n"].value, g["p"].value
        mu = sp.nsimplify(n * p)
        steps.append(Step("Approximate binomial(n, p) by Poisson with mu = np (n large, p small).",
                          r"\mu = n p", rf"\mu = {L(n)} \cdot {L(p)} = {L(mu)}", mu))
    if "asked" in g:
        key = MEANING_MOMENT[g["asked"].meaning]
        res = {"E": mu, "Var": mu, "SD": sp.sqrt(mu)}[key]
        sym = {"E": "E(X)", "Var": r"\mathrm{Var}(X)", "SD": r"\mathrm{SD}(X)"}[key]
        form = {"E": r"E(X) = \mu", "Var": r"\mathrm{Var}(X) = \mu", "SD": r"\mathrm{SD}(X) = \sqrt{\mu}"}[key]
        steps.append(Step("For a Poisson variable mean and variance are both mu.", form,
                          rf"{sym} = {L(res)}", res))
        return steps
    lo, lo_inc, hi, hi_inc = event_of(g)
    first, last = int_range(lo, lo_inc, hi, hi_inc)
    sym = f"P({event_latex('X', lo, lo_inc, hi, hi_inc)})"
    steps.append(Step("Poisson probabilities.", r"P(X = j) = e^{-\mu} \frac{\mu^j}{j!}",
                      origin=Origin.METHOD_TEMPLATE))

    def sub(j):
        return rf"e^{{-{L(mu)}}} \frac{{{L(mu)}^{{{j}}}}}{{{j}!}}"
    if last is None:
        terms = list(range(0, first))
        total = sum((poisson_pmf(mu, j) for j in terms), sp.Integer(0))
        result = sp.simplify(1 - total)
        shown = " + ".join(sub(j) for j in terms[:4]) + (r" + \cdots" if len(terms) > 4 else "")
        steps.append(Step("Infinitely many values: use the complement.",
                          rf"{sym} = 1 - \sum_{{j=0}}^{{{first - 1}}} P(X = j)",
                          rf"{sym} = 1 - \left({shown or '0'}\right)"))
    else:
        terms = list(range(first, last + 1))
        result = sp.simplify(sum((poisson_pmf(mu, j) for j in terms), sp.Integer(0)))
        shown = " + ".join(sub(j) for j in terms[:4]) + (r" + \cdots" if len(terms) > 4 else "")
        steps.append(Step("Add the probabilities of the values in the asked event.",
                          rf"{sym} = \sum_{{j={first}}}^{{{last}}} P(X = j)", rf"{sym} = {shown or '0'}"))
    steps.append(Step("Compute.", sym, rf"{sym} = {L(result)} \approx {float(result):.4f}", result))
    return steps


TEMPLATE = MethodTemplate(
    id="dist.poisson",
    topic_code="3.5",
    name_en="Poisson distribution (counts, Poisson approximation)",
    name_da="Poissonfordelingen (antal, Poisson-approksimation)",
    triggers=(
        Trigger(r"\bpoisson", 3.0, "'Poissonfordelt' / 'Poisson'"),
        Trigger(r"\b(sjaeldne|rare events|tilfaeldigt i tid|random times)\b", 1.0, "rare events / random times"),
        Trigger(r"\b(i gennemsnit|on average)\b.{0,30}\b(per|pr|om|i timen|an hour|a day)\b", 1.0,
                "an average count per time unit"),
        Trigger(r"\b(antal|antallet|number of)\b", 0.3, "a count"),
        Trigger(r"\b(approksim|approximat|tilnaerm)", 0.5, "an approximation is asked"),
    ),
    recognise=(
        "X counts occurrences of something rare or random in an interval of time/space, with a known mean.",
        "Or: binomial(n, p) with n large and p small, and the question asks for an approximation.",
    ),
    method=(
        "Name the variable X = the count, and read the mean mu (Pitman's lambda or mu).",
        "If the rate is per time unit, multiply it by the length of the interval asked about.",
        "For the approximation to binomial(n, p) use mu = np.",
        "Write the asked event as a set of values of X; use the complement if the set is infinite.",
        "Use P(X = j) = e^(-mu) mu^j / j! and add.",
    ),
    formulas=(
        Formula("Poisson probabilities", r"P(X = k) = e^{-\mu} \frac{\mu^k}{k!}", (PITMAN_3_5,), "k = 0, 1, 2, ..."),
        Formula("Mean and variance", r"E(X) = \mathrm{Var}(X) = \mu", (PITMAN_3_5,)),
        Formula("Poisson approximation", r"\text{binomial}(n, p) \approx \text{Poisson}(np)", (PITMAN_2_4,),
                "n large, p small"),
        Formula("Sum of independent Poissons", r"X_1 + X_2 \sim \text{Poisson}(\mu_1 + \mu_2)", (PITMAN_3_5,),
                "X_1, X_2 independent"),
    ),
    traps=(
        "Not scaling the rate: 2 per hour over 3 hours is mu = 6.",
        "P(X >= k) needs the complement 1 - P(X <= k-1); forgetting P(X = 0) in the sum.",
        "'More than 2' is X >= 3 for a count, not X >= 2.",
        "The standard deviation is sqrt(mu), not mu.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_3_5, PITMAN_2_4),
)

__all__ = ["TEMPLATE", "Doc", "Hit", "Event", "NUM", "SNUM", "to_value", "two_args", "events", "event_givens",
           "event_of", "event_latex", "int_range", "resolve_asked", "check_leftover", "asked_given",
           "MOMENT_MEANING", "MEANING_MOMENT", "overlaps", "normalise"]
