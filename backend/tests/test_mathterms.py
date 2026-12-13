"""Math keyword index. All sentences are synthetic, written for these tests."""
from __future__ import annotations

import time

import pytest

from dtu02405.search.mathterms import TOKENS, as_fts_text, extract, labels, overlap


def has(text: str, *tokens: str) -> None:
    got = extract(text)
    for t in tokens:
        assert t in got, f"{t} missing from {got} for {text!r}"


def lacks(text: str, *tokens: str) -> None:
    got = extract(text)
    for t in tokens:
        assert t not in got, f"unexpected {t} in {got} for {text!r}"


@pytest.mark.parametrize("text", [
    "Levetiden er eksponentialfordelt med rate 3.",
    "Antag at eksponentialfordelingen har middelværdi 2.",
    "The waiting time has an exponential distribution.",
    "Let T ~ Exp(λ) with λ = 0.5.",
    "T is exponentially distributed with rate 1/4.",
])
def test_exponential_synonyms(text: str) -> None:
    has(text, "dist:exponential")


def test_exponential_function_is_not_a_distribution() -> None:
    lacks("Brug eksponentialfunktionen til at omskrive udtrykket.", "dist:exponential")
    lacks("The exponential function grows fast.", "dist:exponential")


@pytest.mark.parametrize("text, token", [
    ("Højden er normalfordelt med spredning 7.", "dist:normal"),
    ("X ~ N(10, 4) og Y er uafhængig af X.", "dist:normal"),
    ("Antallet af fejl er binomialfordelt.", "dist:binomial"),
    ("Let K ~ Bin(20, 0.3).", "dist:binomial"),
    ("Antallet af kunder er poissonfordelt med middelværdi 4.", "dist:poisson"),
    ("Antal forsøg til første succes er geometrisk fordelt.", "dist:geometric"),
    ("Antallet af røde kort følger en hypergeometrisk fordeling.", "dist:hypergeometric"),
    ("U er ligefordelt på intervallet (0,1).", "dist:uniform"),
    ("Let U ~ U(0, 2).", "dist:uniform"),
    ("The sum has a gamma distribution with shape 3.", "dist:gamma"),
    ("Y følger en betafordeling.", "dist:beta"),
    ("Antal forsøg til tredje succes er negativ binomialfordelt.", "dist:negative_binomial"),
    ("(X, Y) har en bivariat normalfordeling med ρ = 0.5.", "dist:bivariate_normal"),
    ("R er Rayleigh-fordelt.", "dist:rayleigh"),
    ("Z^2 has a chi-square distribution with one degree of freedom.", "dist:chisquare"),
    ("Antal af hver farve er multinomialfordelt.", "dist:multinomial"),
])
def test_distributions(text: str, token: str) -> None:
    has(text, token)


def test_negative_binomial_is_not_plain_binomial_and_hyper_not_geometric() -> None:
    lacks("Antal forsøg er negativ binomialfordelt.", "dist:binomial")
    lacks("X er hypergeometrisk fordelt.", "dist:geometric")
    lacks("Find summen af den geometriske række.", "dist:geometric")


@pytest.mark.parametrize("text, token", [
    ("Bestem middelværdien af X.", "op:expectation"),
    ("Find den forventede værdi.", "op:expectation"),
    ("Compute E(X) and E[X^2].", "op:expectation"),
    ("Bestem variansen.", "op:variance"),
    ("Find Var(Y).", "op:variance"),
    ("Find V(X).", "op:variance"),
    ("Hvad er spredningen?", "op:sd"),
    ("Beregn standardafvigelsen.", "op:sd"),
    ("Compute SD(X).", "op:sd"),
    ("Find Cov(X,Y).", "op:covariance"),
    ("Bestem kovariansen mellem X og Y.", "op:covariance"),
    ("Find korrelationskoefficienten.", "op:correlation"),
    ("Compute Corr(X, Y).", "op:correlation"),
    ("Bestem den betingede middelværdi af X givet Y.", "op:conditional_expectation"),
    ("Find E(X|Y).", "op:conditional_expectation"),
    ("Find E[X | Y = y].", "op:conditional_expectation"),
    ("Hvad er den betingede sandsynlighed for A?", "op:conditional_probability"),
    ("Find P(A|B).", "op:conditional_probability"),
    ("Find P(X > 2 | X > 1).", "op:conditional_probability"),
    ("Find P(X ∈ (1,2) | Y = 0).", "op:conditional_probability"),
    ("Angiv fordelingsfunktionen for X.", "op:cdf"),
    ("Find F_X(x) for x > 0.", "op:cdf"),
    ("Find tæthedsfunktionen for Y.", "op:pdf"),
    ("The density of X is f_X(x) = 2x.", "op:pdf"),
    ("Find punktsandsynlighederne for N.", "op:pmf"),
    ("Find den momentgenererende funktion M_X(t).", "op:mgf"),
    ("Bestem 95%-fraktilen.", "op:quantile"),
    ("Find F^{-1}(0.9).", "op:quantile"),
    ("Hvad er medianen?", "op:median"),
])
def test_operators(text: str, token: str) -> None:
    has(text, token)


@pytest.mark.parametrize("text, token", [
    ("Brug Bayes' formel.", "concept:bayes"),
    ("Brug loven om total sandsynlighed.", "concept:total_probability"),
    ("By the law of total probability...", "concept:total_probability"),
    ("X og Y er uafhængige.", "concept:independence"),
    ("Let X1, X2 be i.i.d. random variables.", "concept:independence"),
    ("Brug inklusion-eksklusion.", "concept:inclusion_exclusion"),
    ("Find P(A ∪ B).", "concept:inclusion_exclusion"),
    ("Eksponentialfordelingen er hukommelsesløs.", "concept:memoryless"),
    ("Brug den centrale grænseværdisætning.", "concept:clt"),
    ("Use a normal approximation to the binomial.", "concept:clt"),
    ("Ifølge de store tals lov ...", "concept:lln"),
    ("Brug Markovs ulighed.", "concept:markov_inequality"),
    ("Use Chebyshev's inequality.", "concept:chebyshev"),
    ("Kunder ankommer som en Poissonproces.", "concept:poisson_process"),
    ("Find fordelingen af den mindste af tre levetider.", "concept:order_statistics"),
    ("Find the distribution of the largest value.", "concept:order_statistics"),
    ("Let M = max(X, Y).", "concept:order_statistics"),
    ("Find fordelingen af summen af to uafhængige variable.", "concept:convolution"),
    ("Find the density of X + Y.", "concept:convolution"),
    ("Find tætheden af Y = X^2.", "concept:change_of_variable"),
    ("Use a transformation of the density.", "concept:change_of_variable"),
    ("Den simultane tæthed er f(x, y) = 2.", "concept:joint_density"),
    ("Find den marginale fordeling af X.", "concept:marginal"),
    ("På hvor mange måder kan holdet vælges?", "concept:counting"),
    ("In how many ways can 4 books be ordered?", "concept:counting"),
    ("Brug binomialkoefficienten.", "concept:counting"),
    ("Der trækkes 3 kugler uden tilbagelægning.", "concept:sampling_without_replacement"),
    ("Five cards are drawn without replacement.", "concept:sampling_without_replacement"),
    ("Der trækkes med tilbagelægning.", "concept:sampling_with_replacement"),
    ("Lad I være en indikatorvariabel.", "concept:indicator"),
    ("Brug kontinuitetskorrektion.", "concept:continuity_correction"),
    ("Find hazardraten λ(t).", "concept:hazard_rate"),
    ("Brug symmetri.", "concept:symmetry"),
    ("Standardiser: Z = (X - μ)/σ.", "concept:standardize"),
])
def test_concepts(text: str, token: str) -> None:
    has(text, token)


def test_symbols() -> None:
    has("Φ(1.96) med λ, σ, μ og ρ", "sym:phi", "sym:lambda", "sym:sigma", "sym:mu", "sym:rho")
    has("parameter lambda and mu", "sym:lambda", "sym:mu")
    has(r"Use $\Phi(z)$ and $\lambda$", "sym:phi", "sym:lambda")
    has("σ² = 4", "op:variance", "sym:sigma")


def test_summation_sigma_is_not_sym_sigma() -> None:
    lacks("Σ_i x_i", "sym:sigma")


def test_pdf_ring_artefacts_and_hyphenation() -> None:
    text = "P˚a hvor mange m˚ader kan man\nudtage kort uden tilbagelæg-\nning?"
    has(text, "concept:counting", "concept:sampling_without_replacement")


def test_accent_loss_variants() -> None:
    has("pa hvor mange mader kan det gores", "concept:counting")
    has("Brug den centrale graensevaerdisaetning", "concept:clt")
    has("uden tilbagelaegning", "concept:sampling_without_replacement")
    has("X og Y er uafhaengige og hukommelseslos", "concept:independence", "concept:memoryless")
    has("middelvardi og taethed", "op:expectation", "op:pdf")


def test_ligatures_and_latex() -> None:
    has("Find the deﬁned density f_X(x)", "op:pdf")
    has(r"Compute $\mathbb{E}[X \mid Y]$", "op:conditional_expectation")
    has(r"$P(A \mid B)$", "op:conditional_probability")


def test_pdf_bar_rendered_as_j() -> None:
    has("Find P(A j B) og E(X j Y)", "op:conditional_probability", "op:conditional_expectation")


def test_binomial_coefficient_split_across_lines() -> None:
    has("Antal udfald er (10\n3) i alt", "concept:counting")
    has("there are 5! orderings", "concept:counting")
    has("n choose k", "concept:counting")


def test_false_positives_letters_in_words() -> None:
    text = "Every Ex-member Velkommen to the event; Vi ser på en Venn figur. Option E (3)."
    lacks(text, "op:expectation", "op:variance")


def test_false_positive_bar_outside_probability() -> None:
    lacks("Afstanden |x - y| er mindre end 1 og a | b.", "op:conditional_probability",
          "op:conditional_expectation")


def test_false_positive_plain_text() -> None:
    assert extract("Det regner i dag og vi går en tur i skoven.") == []
    assert extract("") == []


def test_plain_expectation_is_not_conditional() -> None:
    got = extract("Find E(X) og P(A ∩ B).")
    assert "op:expectation" in got
    assert "op:conditional_expectation" not in got
    assert "op:conditional_probability" not in got


def test_order_dedupe_and_namespaces() -> None:
    got = extract("Varians. X er normalfordelt. Variansen igen. Normalfordeling igen.")
    assert got[:2] == ["op:variance", "dist:normal"]
    assert len(got) == len(set(got))
    for t in got + list(TOKENS):
        assert t.split(":")[0] in {"dist", "op", "concept", "sym"}
        assert t == t.lower() and t.isascii()


def test_danish_and_english_give_same_tokens() -> None:
    da = extract("Lad X være eksponentialfordelt. Find variansen af X.")
    en = extract("Let X be exponentially distributed. Find the variance of X.")
    sy = extract("X ~ Exp(2). Find Var(X).")
    assert {"dist:exponential", "op:variance"} <= set(da) & set(en) & set(sy)


def test_as_fts_text() -> None:
    assert as_fts_text("X er eksponentialfordelt; find variansen") == "dist_exponential op_variance"
    assert as_fts_text("intet her") == ""


def test_overlap() -> None:
    a = ["dist:exponential", "op:variance", "concept:memoryless"]
    b = ["op:variance", "dist:exponential", "dist:poisson"]
    o = overlap(a, b)
    assert o["shared"] == ["dist:exponential", "op:variance"]
    assert o["only_a"] == ["concept:memoryless"]
    assert o["only_b"] == ["dist:poisson"]
    assert o["jaccard"] == pytest.approx(0.5)
    assert overlap([], [])["jaccard"] == 0.0
    assert overlap(a, a)["jaccard"] == 1.0


def test_labels() -> None:
    toks = ["dist:exponential", "op:variance", "made:up"]
    assert labels(toks) == ["Eksponentialfordeling", "Varians", "made:up"]
    assert labels(toks, "en") == ["Exponential distribution", "Variance", "made:up"]


def test_every_token_has_labels() -> None:
    for t in TOKENS:
        da, en = labels([t]), labels([t], "en")
        assert da[0] != t and en[0] != t


def test_speed_on_5000_chars() -> None:
    chunk = ("Lad X være eksponentialfordelt med λ = 2 og Y normalfordelt. Find Var(X), E[X | Y = y], "
             "P(A ∩ B) og Φ(1.96). På hvor mange måder kan 3 kugler udtages uden tilbagelægning? ")
    text = (chunk * (5000 // len(chunk) + 1))[:5000]
    extract(text)
    n = 20
    start = time.perf_counter()
    for _ in range(n):
        extract(text)
    per_call = (time.perf_counter() - start) / n
    assert per_call < 0.005, f"{per_call * 1000:.2f} ms per call"
