"""Math keyword index: map Danish/English exam text to canonical concept tokens.

"eksponentialfordelt", "exponential distribution" and "Exp(λ)" all become
``dist:exponential``. Input goes through the same PDF-artefact repair as search,
and Danish letters are folded (æ→ae, ø→oe, å→aa) so text that lost its accents
still matches. Tokens use the namespaces ``dist:``, ``op:``, ``concept:``, ``sym:``.
"""
from __future__ import annotations

import re

from ..textnorm import for_search

# Accent-tolerant fragments: "æ" may arrive as "ae", "a" or "e"; "ø" as "oe"/"o"; "å" as "aa"/"a".
_FRAG = {"{AE}": "(?:ae|a|e)", "{OE}": "(?:oe|o)", "{AA}": "\\s?(?:aa|a)"}

_FOLD = str.maketrans({
    "æ": "ae", "Æ": "Ae", "ø": "oe", "Ø": "Oe", "å": "aa", "Å": "Aa",
    "ä": "a", "Ä": "A", "ö": "o", "Ö": "O", "ü": "u", "Ü": "U", "é": "e", "è": "e", "É": "E",
    "−": "-", "–": "-", "—": "-", "∣": "|", "’": "'", "‘": "'", "´": "'",
    "\u00b5": "μ",
})

# Optional "|" stand-ins: LaTeX "\mid", and the "j" some PDF fonts emit for "|".
_MID = re.compile(r"\\mid\b|\\vert\b")
_PDF_BAR = re.compile(r"(?<=[A-Za-z0-9)\]}])\s+j\s+(?=[A-Za-z0-9({\[])")

# Balanced-ish argument of P(...) / E(...) up to a "|": allows one nesting level.
_ARG = r"[^()\[\]|]{0,60}(?:[(\[][^()\[\]]{0,30}[)\]][^()\[\]|]{0,60}){0,3}"

# (token, case-sensitive patterns run on folded text, case-insensitive patterns run on lowercased text)
_RULES: list[tuple[str, list[str], list[str]]] = [
    # --- distributions ---------------------------------------------------------
    ("dist:bivariate_normal", [], [
        r"\bbivariat\w*[\s-]+(?:standard\s*)?normal\w*", r"\bbivariate\s+gauss\w*", r"\bbinormal\w*",
        r"\bto-?\s?dimensional\w*[\s-]+normal\w*", r"\btwo-?\s?dimensional\s+normal\w*"]),
    ("dist:negative_binomial", [r"\bNegBin\s*\("], [
        r"\bnegativ(?:e|t)?[\s-]*binomial\w*", r"\bnegbin\w*"]),
    ("dist:hypergeometric", [r"\bHG\s*\(", r"\bHypGeo\w*\s*\("], [r"\bhypergeometri\w*", r"\bhyper-geometri\w*"]),
    ("dist:exponential", [r"\bExp\s*\(", r"\bExpo\s*\("], [
        r"\beksponential(?!\s*-?\s*funktion|\s*-?\s*v{AE}kst|\s*-?\s*r{AE}kke)\w*",
        r"\bexponential(?:ly)?(?!\s+function|\s+growth|\s+series)\b", r"\bexponentials\b",
        r"\bexp\s*\(\s*(?:λ|lambda|\\lambda|rate|1/)", r"\bexp\s*\(\s*\d+(?:[.,]\d+)?\s*\)\s*-?\s*(?:fordel|distrib)"]),
    ("dist:normal", [r"(?<![\w])N\s*\(\s*[-\w.μ]+\s*,\s*[\w.σ^/√]+"], [
        r"\bnormal\s*-?\s*fordel\w*", r"\bnormalfordel\w*", r"\bnormal(?:ly)?\s+distribut\w*",
        r"\bnormal\s+(?:random|variable|curve|density|approximation|table)\w*", r"\bgauss\w*",
        r"\bstandard\s*-?\s*normal\w*", r"\bnormalapproksimation\w*", r"\bnormal\s*-?\s*approksimation\w*"]),
    ("dist:binomial", [r"\bBin(?:omial)?\s*\(\s*\w+\s*,", r"\bB\s*\(\s*n\s*,\s*p\s*\)"], [
        r"(?<!negative )(?<!negativ )(?<!negative-)\bbinomial(?!\s*-?\s*(?:koef|coef))\w*"]),
    ("dist:poisson", [r"\bPo(?:is|iss|isson)?\s*\(\s*(?:λ|μ|\d|\w\s*\))"], [
        r"\bpoisson(?!\s*-?\s*(?:proce|ankomst|arrival|stream|scatter))\w*"]),
    ("dist:geometric", [r"\bGeom?\s*\("], [
        r"(?<!hyper)\bgeometri(?:sk|c)\w*+(?!\s+(?:series|sum|r{AE}kke|mean|middel|progression))"]),
    ("dist:uniform", [r"(?<![\w])U\s*\(\s*[-\w.]+\s*,\s*[-\w.]+\s*\)", r"\bUnif\s*\("], [
        r"\buniform\w*", r"\bligefordel\w*", r"\bj{AE}vnt\s+fordel\w*", r"\bj{AE}vn\s+fordeling\w*",
        r"\brektangul{AE}r\w*\s+fordel\w*"]),
    ("dist:gamma", [r"\bGamma\s*\(\s*[^,()]+,", r"Γ\s*\("], [
        # waiting time until the r-th event of a Poisson process
        r"\b(?:det|den)\s+(?:andet|anden|tredje|fjerde|femte|sjette|\w+'?te)\s+(?:\w+\s+)?"
        r"(?:indtr{AE}ffer|ankommer|sker|kommer|forekommer)",
        r"\b(?:second|third|fourth|fifth|sixth|\w+th)\s+(?:\w+\s+)?(?:arrival|arrives|occurs|happens|event)",
        r"\bgamma\s*-?\s*(?:fordel|distribut)\w*", r"\bgammafordel\w*", r"\bgamma\s*\(\s*[^,()]+,"]),
    ("dist:beta", [r"\bBeta\s*\(\s*[^,()]+,"], [
        r"\bbeta\s*-?\s*(?:fordel|distribut)\w*", r"\bbetafordel\w*", r"\bbeta\s*\(\s*[^,()]+,"]),
    ("dist:rayleigh", [], [r"\brayleigh\w*"]),
    ("dist:chisquare", [r"χ\s*\^?\s*2", r"χ"], [
        r"\bchi\s*-?\s*(?:square|squared|i\s*anden|kvadrat)\w*", r"\bchi\^?2\b", r"\bkhi\s*-?\s*i\s*anden"]),
    ("dist:multinomial", [], [r"\bmultinomial\w*", r"\bpolynomialfordel\w*"]),
    ("dist:bernoulli", [r"\bBern(?:oulli)?\s*\("], [r"\bbernoulli\w*"]),
    # --- operators -------------------------------------------------------------
    ("op:conditional_expectation", [r"(?<![\w])E\s*\}?\s*[\[(]" + _ARG + r"\|"], [
        r"\bbetinge\w*\s+(?:middelv{AE}rdi|forvent\w*)", r"\bconditional\s+(?:expect\w*|mean)",
        r"\btotal\s+expectation", r"\biterere\w*\s+forvent\w*", r"\biterated\s+expectation\w*",
        r"\bden\s+totale\s+middelv{AE}rdi"]),
    ("op:expectation", [r"(?<![\w])E\s*\}?\s*[\[(]\s*(?!\d+\s*[\])])[^\])]", r"(?<![\w])E\s*[A-Z]\b(?![\w(])"], [
        r"\bmiddelv{AE}rdi\w*", r"\bforventning\w*", r"\bforventet\w*", r"\bforventede\w*",
        r"\bexpected\b", r"\bexpectations?\b", r"\bexpectation\b", r"\bmean\b", r"\bgennemsnit\w*",
        r"\bmathbb\s*\{?\s*e\b"]),
    ("op:variance", [r"(?<![\w])V\s*\[?\(?\s*[A-Z](?:_?\w)?\s*[\])]", r"\bVar\s+[A-Z]\b", r"σ\s*\^?\s*\{?2"], [
        r"\bvarians\w*", r"\bvariance\w*", r"\bvar\s*[\[(]\s*[a-z]", r"\bsigma\s*\^\s*\{?2", r"\bsigma2\b"]),
    ("op:sd", [r"\bSD\b", r"\bStd\s*\("], [
        r"\bspredning\w*", r"\bstandardafvig\w*", r"\bstandard\s*-?\s*deviation\w*", r"\bsd\s*\(",
        r"\bstandard\s*-?\s*afvigelse\w*"]),
    ("op:covariance", [], [r"\bkovarians\w*", r"\bcovarian\w*", r"\bcov\s*[\[(]"]),
    ("op:correlation", [r"ρ\s*\(\s*[A-Z]"], [
        r"\bkorrelation\w*", r"\bkorreler\w*", r"\bcorrelat\w*", r"\bcorr?\s*[\[(]", r"\bukorreler\w*",
        r"\buncorrelat\w*"]),
    ("op:conditional_probability", [r"(?<![\w])P(?:r)?\s*[\[(]" + _ARG + r"\|"], [
        r"\bbetinge\w*\s+sandsynlighed\w*", r"\bconditional\s+probabilit\w*", r"\bbetinget\s+af\b",
        r"\bconditional\s+(?:distribution|density|pmf|pdf)\w*", r"\bbetinge\w*\s+(?:fordeling|t{AE}thed)\w*"]),
    ("op:cdf", [r"(?<![\w])F_?\{?[A-Z]?\}?\s*\(\s*[a-z]\s*\)", r"(?<![\w])F_?\{?[A-Z]\}?\s*\(\s*[-\d.]"], [
        r"\bfordelingsfunktion\w*", r"\bcumulative\s+distribut\w*", r"\bcdf\w*\b",
        r"\bdistribution\s+function\w*", r"\bc\.d\.f\b"]),
    ("op:pdf", [r"(?<![\w])f_?\{?[A-Z]\}?\s*\(\s*[a-z\d]"], [
        r"t{AE}thed\w*", r"\bdensit\w*", r"\bpdf\b", r"\bp\.d\.f\b"]),
    ("op:pmf", [], [
        r"\bpunktsandsynlighed\w*", r"\bprobability\s+mass\w*", r"\bpmf\b", r"\bsandsynlighedsfunktion\w*",
        r"\bp\.m\.f\b", r"\b(?:pr{AE}cis|netop|exactly)\s+(?:\d+|en|et|to|tre|one|two|three)\b"]),
    ("op:mgf", [r"(?<![\w])M_?\{?[A-Z]\}?\s*\(\s*t\s*\)"], [
        r"\bmoment\s*-?\s*generat\w*", r"\bmomentgenererende\w*", r"\bmomentfrembringende\w*", r"\bmgf\w*\b"]),
    ("op:quantile", [r"(?<![\w])F_?\{?[A-Z]?\}?\s*\^?\s*\{?\s*-\s*1\s*\}?\s*\(", r"Φ\s*\^?\s*\{?\s*-\s*1"], [
        r"\bkvantil\w*", r"\bquantil\w*", r"\bpercentil\w*", r"\bfraktil\w*", r"\bphi\s*\^\s*\{?\s*-\s*1",
        r"\binverse\s+(?:cdf|distribution\s+function)"]),
    ("op:median", [], [r"\bmedian\w*"]),
    # --- concepts --------------------------------------------------------------
    ("concept:bayes", [], [
        r"\bbayes\w*", r"\bbayes'",
        # inverse conditioning on a test/alarm signal, the usual Bayes set-up without the name
        r"\b(?:givet|given)\s+(?:at\s+|that\s+)?(?:\w+\s+){0,4}(?:positiv|alarm|markere|flag|udl{OE}s|testes)\w*",
        r"\b(?:positiv\w*|alarm\w*|markeret|flagged|udl{OE}s\w*)\b.{0,200}?\b(?:faktisk|virkelig|actually|really)\b"]),
    ("concept:total_probability", [], [
        r"\bloven\s+om\s+(?:den\s+)?total\w*\s+sandsynlighed\w*", r"\btotal\w*\s+sandsynlighed\w*",
        r"\btotal\s+probabilit\w*", r"\blaw\s+of\s+total\b", r"\btotalsandsynlighed\w*"]),
    ("concept:independence", [], [
        r"\buafh{AE}ngig\w*", r"\bindependen\w*", r"\bi\.\s?i\.\s?d\b", r"\biid\b"]),
    ("concept:inclusion_exclusion", [r"(?<![\w])P\s*\([^()]*∪"], [
        r"\binklusion\w*\s*-?\s*(?:og\s+)?eksklusion\w*", r"\binclusion\s*-?\s*(?:and\s+)?exclusion\w*",
        r"\bexclusion\s*-?\s*inclusion\w*", r"\binklusions\s*-?\s*eksklusions\w*"]),
    ("concept:memoryless", [], [
        r"\bhukommelsesl{OE}s\w*", r"\bmemoryless\w*",
        # "has already worked 3 years ... at least 2 years more": conditioning on survival so far
        r"\b(?:har|have|has)\s+(?:allerede\s+|already\s+)?(?:k{OE}rt|fungeret|virket|levet|ventet|holdt|"
        r"v{AE}ret\s+i\s+(?:brug|drift)|worked|lasted|run|waited|survived|been\s+(?:working|running|waiting))\b"
        r".{0,160}?\b(?:mere|yderligere|endnu|more|longer|further|additional)\b",
        r"\b(?:allerede|already)\b.{0,160}?\b(?:mere|yderligere|more|longer|further|additional)\b", r"\black\s+of\s+memory", r"\buden\s+hukommelse\b",
        r"\bmemory\s*-?\s*less\w*"]),
    ("concept:clt", [r"\bCLT\b", r"\bCGS\b"], [
        r"\bcentral\w*\s+gr{AE}nsev{AE}rdis{AE}tning\w*", r"\bgr{AE}nsev{AE}rdis{AE}tning\w*",
        r"\bcentral\s+limit\w*", r"\bnormal\s*-?\s*approksimation\w*", r"\bnormalapproksimation\w*",
        r"\bnormal\s+approximation\w*", r"\bapproximately\s+normal\w*", r"\btiln{AE}rme\w*\s+normalfordelt\w*",
        r"\bapproksimativt\s+normalfordelt\w*", r"\bapproksimer\w*\s+(?:med\s+)?(?:en\s+)?normal\w*"]),
    ("concept:lln", [r"\bLLN\b"], [
        r"\bstore\s+tals\s+lov\w*", r"\blaw\s+of\s+(?:the\s+)?large\s+numbers", r"\blaw\s+of\s+averages"]),
    ("concept:markov_inequality", [], [r"\bmarkov'?s?\s*-?\s*(?:ulighed|inequalit)\w*"]),
    ("concept:chebyshev", [], [
        r"\b(?:chebyshev|chebychev|chebyschev|tchebychev|tchebycheff|tjebysjev|tjebychev|chebysjev|"
        r"tschebyscheff|cebysev)\w*"]),
    ("concept:poisson_process", [], [
        r"\bpoisson\s*-?\s*proce(?:s|ss)\w*", r"\bpoissonproces\w*", r"\bpoisson\s+(?:arrival|stream|scatter)\w*",
        r"\bankomstproces\w*", r"\barrival\s+process\w*", r"\bpoissonankomst\w*", r"\bpoisson\s+ankomst\w*"]),
    ("concept:order_statistics", [r"(?<![\w])X\s*_?\s*\(\s*(?:k|\d|n)\s*\)"], [
        r"\bordensstatisti\w*", r"\border\s+statisti\w*", r"\bmindste\b", r"\bst{OE}rste\b",
        r"\bminimum\w*", r"\bmaksimum\w*", r"\bmaximum\w*", r"\bmin\s*[\[({]", r"\bmax\s*[\[({]",
        r"\b(?:smallest|largest)\b", r"\bk'?(?:te|th)\s+(?:mindste|st{OE}rste|smallest|largest)"]),
    ("concept:convolution", [
        r"(?<![\w])X\s*_?\s*\{?1\}?\s*\+\s*(?:\.\.\.|…|⋯|·\s*·\s*·|X\s*_?\s*\{?2)", r"(?<![\w])X\s*\+\s*Y\b"], [
        r"\bfoldning\w*", r"\bconvolution\w*", r"\bconvolv\w*",
        r"\bsum\s+of\s+(?:\w+\s+){0,2}independent", r"\bsummen\s+af\s+(?:\w+\s+){0,2}uafh{AE}ngig\w*",
        r"\bsum\s+af\s+(?:\w+\s+){0,2}uafh{AE}ngig\w*"]),
    ("concept:change_of_variable", [
        r"(?<![\w])[YZW]\s*=\s*-?\s*\d*[.,]?\d*\s*(?:ln|log)\b",
        r"(?<![\w])Y\s*=\s*(?:g\s*\(|e\s*\^|-?\s*ln\b|-?\s*log\b|√|sqrt|X\s*\^|X\s*[23]\b|1\s*/\s*X|"
        r"\d*[.,]?\d*\s*X\s*\^|\(?\s*X\s*\)?\s*\^)"], [
        r"\btransformation\w*", r"\btransformere\w*", r"\btransformed\b", r"\bchange\s+of\s+variable\w*",
        r"\bvariabelskift\w*", r"\bjacobi\w*", r"\bjakobi\w*", r"\bdensit\w*\s+of\s+g\s*\("]),
    ("concept:joint_density", [r"(?<![\w])f_?\{?X\s*,?\s*Y\}?\s*\(", r"(?<![\w])f\s*\(\s*x\s*,\s*y\s*\)"], [
        r"\bsimultan\w*", r"\bjoint\w*", r"\bf{AE}lles\s+fordeling\w*", r"\bf{AE}lles\s+t{AE}thed\w*"]),
    ("concept:marginal", [], [r"\bmarginal\w*", r"\brandfordeling\w*", r"\brandt{AE}thed\w*"]),
    ("concept:counting", [r"(?<![\w])C\s*\(\s*\w+\s*,\s*\w+\s*\)", r"\(\s*\d+\s+\d+\s*\)", r"\b\d+\s*!",
                          r"(?<![\w])n\s*!"], [
        r"\bhvor\s+mange\s+(?:forskellige\s+)?m{AA}\s?der", r"\bantal\s+(?:forskellige\s+)?m{AA}\s?der",
        r"\bp{AA}\s+hvor\s+mange", r"\bhow\s+many\s+(?:different\s+)?ways", r"\bnumber\s+of\s+ways",
        r"\bpermutation\w*", r"\bkombination\w*", r"\bcombination\w*", r"\bcombinatori\w*", r"\bkombinatori\w*",
        r"\bbinomial\s*-?\s*(?:koef|coef)\w*", r"\bbinomialkoef\w*", r"\bchoose\b", r"\bbinom\s*\{",
        r"\(\s*\w+\s+over\s+\w+\s*\)", r"\bn\s+over\s+k\b"]),
    ("concept:sampling_without_replacement", [], [
        r"\buden\s+tilbagel{AE}gning\w*", r"\bwithout\s+replac\w*", r"\buden\s+at\s+l{AE}gge\s+\w+\s*tilbage",
        r"\bwithout\s+putting\s+\w+\s+back", r"\buden\s+tilbage-?\s*l{AE}gning"]),
    ("concept:sampling_with_replacement", [], [
        r"\bmed\s+tilbagel{AE}gning\w*", r"\bwith\s+replac\w*", r"\bmed\s+tilbage-?\s*l{AE}gning"]),
    ("concept:indicator", [r"(?<![\w])1\s*_\s*\{?[A-Z]"], [r"\bindikator\w*", r"\bindicator\w*"]),
    ("concept:continuity_correction", [], [
        r"\bkontinuitetskorrektion\w*", r"\bkontinuitets\s*-?\s*korrektion\w*", r"\bcontinuity\s+correct\w*",
        r"\bhalv\w*\s+korrektion\w*", r"\bheltalskorrektion\w*"]),
    ("concept:hazard_rate", [], [
        r"\bhazard\w*", r"\bfejlrate\w*", r"\bfejlintensitet\w*", r"\bfailure\s+rate\w*", r"\bd{OE}dsintensitet\w*",
        r"\bintensitetsfunktion\w*"]),
    ("concept:survival", [], [
        r"\bsurvival\s+function\w*", r"\boverlevelses\s*-?\s*funktion\w*", r"\boverlevelsessandsynlighed\w*"]),
    ("concept:symmetry", [], [r"\bsymmetr\w*"]),
    ("concept:standardize", [r"Φ", r"(?<![\w])Z\s*=\s*\(?\s*[A-Z]\s*-", r"\(\s*[A-Z]\s*-\s*(?:μ|mu|E)\b"], [
        r"\bstandardiser\w*", r"\bstandardiz\w*", r"\bstandardis\w*", r"\bstandard\s*-?\s*normal\w*",
        r"\bstandardnormal\w*", r"\bphi\s*\(", r"\bz\s*-?\s*score\w*", r"\bnormalfordelingstabel\w*",
        r"\bnormal\s+table\w*"]),
    # --- symbols ---------------------------------------------------------------
    ("sym:phi", [r"Φ", r"φ", r"ϕ"], [r"\bphi\b"]),
    ("sym:lambda", [r"λ"], [r"\blambda\b", r"\blamda\b"]),
    ("sym:sigma", [r"σ"], [r"\bsigma\b"]),
    ("sym:mu", [r"μ"], [r"\bmu\b"]),
    ("sym:rho", [r"ρ"], [r"\brho\b"]),
]


# A leading "\\b" or "(?<![\\w])" before a literal word character hides the literal from the regex
# engine's fast prefix scan; "c(?<!\\wc)" is equivalent and about ten times faster.
_LEADING_BOUNDARY = re.compile(r"^(?:\\b|\(\?<!\[\\w\]\))(\w)(?![?*+{])")


def _expand(p: str) -> str:
    for k, v in _FRAG.items():
        p = p.replace(k, v)
    return p


def _fast(p: str) -> re.Pattern[str]:
    m = _LEADING_BOUNDARY.match(p)
    if m and m.group(1) != "_":
        c = re.escape(m.group(1))
        p = f"{c}(?<!\\w{c})" + p[m.end():]
    return re.compile(p)


_LEAD = re.compile(r"^(?:\\b|\(\?<!?[^()]*(?:\([^()]*\))?[^()]*\))*")
_QUANT = set("?*+{")


def _literal_prefix(p: str) -> str:
    """Leading literal text of a regex (after \\b / lookbehinds), used as a cheap prefilter."""
    p = _LEAD.sub("", p, count=1)
    out = []
    for i, ch in enumerate(p):
        if not (ch.isalnum() or ch in "'∪"):
            break
        if i + 1 < len(p) and p[i + 1] in _QUANT:
            break
        out.append(ch)
    return "".join(out)


# Each pattern is compiled on its own: a literal-prefix check ("x in text") is far cheaper than
# letting the regex engine try an alternation at every position.
_Rule = tuple[str, list[tuple[str, re.Pattern[str], bool]]]
_COMPILED: list[_Rule] = [
    (tok, [(_literal_prefix(_expand(pat)), _fast(_expand(pat)), False) for pat in cs]
          + [(_literal_prefix(_expand(pat)), _fast(_expand(pat)), True) for pat in ci])
    for tok, cs, ci in _RULES
]
TOKENS: tuple[str, ...] = tuple(tok for tok, _, _ in _RULES)


def _prepare(text: str) -> tuple[str, str]:
    s = for_search(text).translate(_FOLD)
    s = _MID.sub("|", s)
    s = _PDF_BAR.sub(" | ", s)
    return s, s.lower()


def extract(text: str) -> list[str]:
    """Canonical concept tokens in ``text``, de-duplicated, ordered by first occurrence."""
    if not text:
        return []
    s, low = _prepare(text)
    found: list[tuple[int, int, str]] = []
    for idx, (tok, pats) in enumerate(_COMPILED):
        pos = -1
        for prefix, rx, on_low in pats:
            target = low if on_low else s
            if prefix and prefix not in target:
                continue
            m = rx.search(target)
            if m and (pos < 0 or m.start() < pos):
                pos = m.start()
        if pos >= 0:
            found.append((pos, idx, tok))
    found.sort()
    return [tok for _, _, tok in found]


def as_fts_text(text: str) -> str:
    """Tokens of ``text`` as FTS5-friendly words, e.g. ``"dist_exponential op_variance"``."""
    return " ".join(t.replace(":", "_") for t in extract(text))


def overlap(a: list[str], b: list[str]) -> dict:
    """Compare two token lists: shared / only_a / only_b (stable order) and Jaccard similarity."""
    sa, sb = set(a), set(b)
    shared = [t for t in dict.fromkeys(a) if t in sb]
    only_a = [t for t in dict.fromkeys(a) if t not in sb]
    only_b = [t for t in dict.fromkeys(b) if t not in sa]
    union = len(sa | sb)
    return {"shared": shared, "only_a": only_a, "only_b": only_b,
            "jaccard": (len(shared) / union) if union else 0.0}


_LABELS: dict[str, tuple[str, str]] = {
    "dist:exponential": ("Eksponentialfordeling", "Exponential distribution"),
    "dist:normal": ("Normalfordeling", "Normal distribution"),
    "dist:binomial": ("Binomialfordeling", "Binomial distribution"),
    "dist:poisson": ("Poissonfordeling", "Poisson distribution"),
    "dist:geometric": ("Geometrisk fordeling", "Geometric distribution"),
    "dist:hypergeometric": ("Hypergeometrisk fordeling", "Hypergeometric distribution"),
    "dist:uniform": ("Ligefordeling", "Uniform distribution"),
    "dist:gamma": ("Gammafordeling", "Gamma distribution"),
    "dist:beta": ("Betafordeling", "Beta distribution"),
    "dist:negative_binomial": ("Negativ binomialfordeling", "Negative binomial distribution"),
    "dist:bivariate_normal": ("Bivariat normalfordeling", "Bivariate normal distribution"),
    "dist:rayleigh": ("Rayleighfordeling", "Rayleigh distribution"),
    "dist:chisquare": ("Chi-i-anden-fordeling", "Chi-square distribution"),
    "dist:multinomial": ("Multinomialfordeling", "Multinomial distribution"),
    "dist:bernoulli": ("Bernoullifordeling", "Bernoulli distribution"),
    "op:expectation": ("Middelværdi", "Expectation"),
    "op:variance": ("Varians", "Variance"),
    "op:sd": ("Spredning", "Standard deviation"),
    "op:covariance": ("Kovarians", "Covariance"),
    "op:correlation": ("Korrelation", "Correlation"),
    "op:conditional_expectation": ("Betinget middelværdi", "Conditional expectation"),
    "op:conditional_probability": ("Betinget sandsynlighed", "Conditional probability"),
    "op:cdf": ("Fordelingsfunktion", "Cumulative distribution function"),
    "op:pdf": ("Tæthedsfunktion", "Probability density"),
    "op:pmf": ("Punktsandsynlighed", "Probability mass function"),
    "op:mgf": ("Momentgenererende funktion", "Moment generating function"),
    "op:quantile": ("Fraktil", "Quantile"),
    "op:median": ("Median", "Median"),
    "concept:bayes": ("Bayes' formel", "Bayes' rule"),
    "concept:total_probability": ("Loven om total sandsynlighed", "Law of total probability"),
    "concept:independence": ("Uafhængighed", "Independence"),
    "concept:inclusion_exclusion": ("Inklusion-eksklusion", "Inclusion-exclusion"),
    "concept:memoryless": ("Hukommelsesløshed", "Memoryless property"),
    "concept:clt": ("Den centrale grænseværdisætning", "Central limit theorem"),
    "concept:lln": ("De store tals lov", "Law of large numbers"),
    "concept:markov_inequality": ("Markovs ulighed", "Markov's inequality"),
    "concept:chebyshev": ("Chebyshevs ulighed", "Chebyshev's inequality"),
    "concept:poisson_process": ("Poissonproces", "Poisson process"),
    "concept:order_statistics": ("Ordensstatistik (min/max)", "Order statistics (min/max)"),
    "concept:convolution": ("Sum af uafhængige (foldning)", "Sum of independent variables (convolution)"),
    "concept:change_of_variable": ("Transformation af stokastisk variabel", "Change of variable"),
    "concept:joint_density": ("Simultan fordeling", "Joint distribution"),
    "concept:marginal": ("Marginal fordeling", "Marginal distribution"),
    "concept:counting": ("Kombinatorik", "Counting"),
    "concept:sampling_without_replacement": ("Udtagning uden tilbagelægning", "Sampling without replacement"),
    "concept:sampling_with_replacement": ("Udtagning med tilbagelægning", "Sampling with replacement"),
    "concept:indicator": ("Indikatorvariabel", "Indicator variable"),
    "concept:continuity_correction": ("Kontinuitetskorrektion", "Continuity correction"),
    "concept:hazard_rate": ("Hazardrate (fejlrate)", "Hazard rate"),
    "concept:survival": ("Overlevelsesfunktion", "Survival function"),
    "concept:symmetry": ("Symmetri", "Symmetry"),
    "concept:standardize": ("Standardisering (Φ-tabel)", "Standardization (Φ table)"),
    "sym:phi": ("Φ (standardnormal)", "Φ (standard normal)"),
    "sym:lambda": ("λ (rate)", "λ (rate)"),
    "sym:sigma": ("σ", "σ"),
    "sym:mu": ("μ", "μ"),
    "sym:rho": ("ρ", "ρ"),
}


def labels(tokens: list[str], lang: str = "da") -> list[str]:
    """Human-readable label per token (Danish by default, ``lang="en"`` for English)."""
    i = 1 if lang == "en" else 0
    return [_LABELS[t][i] if t in _LABELS else t for t in tokens]
