"""Synthetic exam corpus for retrieval tests and evaluation.

Everything here is ORIGINAL text written in the style of DTU 02405 exams
(30 multiple-choice questions, options 1-6 with 6 = "Ved ikke"); no real exam
text is reproduced.

Contents
--------
``QUESTIONS``     ~75 questions over 9 sittings (2008-2025), mostly Danish, with
                  English twins of some questions in the 2016 and 2021 sittings.
                  Questions sharing a ``method`` in different years are the
                  "similar questions"; some clusters are deliberate decoys that
                  share vocabulary but need another method (see ``DECOYS``).
``PAGES``         ~15 worked-solution / slide / textbook-note pages.
``EVAL_QUERIES``  ~40 retrieval eval cases (kinds: pasted, paraphrase,
                  cross_lang, short, decoy).

Usage
-----
    from dtu02405.db import connect
    from tests.fixtures.exam_corpus import build_db

    conn = connect(tmp_path / "x.sqlite3")
    corpus = build_db(conn)          # CorpusIds
    corpus.questions["2008_q02_da"]  # -> question.id
    corpus.pages["sol_exp_memoryless"]  # -> page.id

``build_db`` returns a ``CorpusIds`` that is also a ``dict[str, int]``
(question key -> question.id), so ``ids[key]`` works directly; page ids are in
``ids.pages`` and are also available later via ``page_ids(conn)``.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

from dtu02405.ingest.importer import ensure_exam
from dtu02405.ingest.metadata import PRIORITY, DocMeta, classify
from dtu02405.textnorm import fix_pdf_artifacts, for_search

DONT_KNOW = {"da": "Ved ikke", "en": "Do not know"}

QUESTIONS: list[dict] = []


def _q(key: str, exam_date: str, language: str, problem_no: int, question_no: int, problem_text: str,
       stem_text: str, options: list[str], answer: int, topic: str, method: str) -> None:
    assert len(options) == 5 and 1 <= answer <= 5, key
    QUESTIONS.append({
        "key": key, "exam_date": exam_date, "language": language, "problem_no": problem_no,
        "question_no": question_no, "problem_text": problem_text, "stem_text": stem_text,
        "options": [*options, DONT_KNOW[language]], "answer": answer, "topic": topic, "method": method,
    })


# --------------------------------------------------------------------------- 2008 (May)
D = "2008-05-27"
_q("2008_q01_da", D, "da", 1, 1,
   "En fabrik har tre maskiner A, B og C, der producerer henholdsvis 50%, 30% og 20% af alle emner. "
   "Andelen af defekte emner er 2% for A, 3% for B og 5% for C.",
   "Et tilfældigt udvalgt emne er defekt. Hvad er sandsynligheden for, at det er produceret på maskine C?",
   ["10/29", "1/5", "1/29", "9/29", "5/14"], 1, "1.5", "bayes")
_q("2008_q02_da", D, "da", 2, 2,
   "Levetiden T (i år) af en elektronisk komponent antages at være eksponentialfordelt med middelværdi 4 år.",
   "Komponenten har allerede fungeret i 3 år. Hvad er sandsynligheden for, at den fungerer mindst 2 år mere?",
   ["e^{-1/2}", "e^{-5/4}", "e^{-3/4}", "1-e^{-1/2}", "e^{-2}"], 1, "4.2", "exp_memoryless")
_q("2008_q03_da", D, "da", 3, 3,
   "Kunder ankommer til en postbutik ifølge en Poisson-proces med intensitet 6 pr. time.",
   "Hvad er sandsynligheden for, at der ankommer præcis 2 kunder i løbet af et kvarter?",
   ["(1.5^2/2)e^{-1.5}", "(6^2/2)e^{-6}", "1-e^{-1.5}", "1.5e^{-1.5}", "(3^2/2)e^{-3}"], 1,
   "4.2", "poisson_process_count")
_q("2008_q04_da", D, "da", 4, 4,
   "Lad X være uniformt fordelt på intervallet (0,1), og definer Y = -2 ln X.",
   "Hvad er tætheden f_Y(y) for y > 0?",
   ["(1/2)e^{-y/2}", "2e^{-2y}", "e^{-y}", "1/(2y)", "y e^{-y}"], 1, "4.4", "change_of_variable")
_q("2008_q05_da", D, "da", 5, 5,
   "En kasse indeholder 10 sikringer, hvoraf 3 er defekte. Der udtages 4 sikringer tilfældigt uden "
   "tilbagelægning.",
   "Hvad er sandsynligheden for, at præcis 1 af de udtagne sikringer er defekt?",
   ["1/2", "3/10", "1/6", "0.4116", "1/3"], 1, "2.5", "hypergeometric")
_q("2008_q06_da", D, "da", 6, 6,
   "Ved en julefrokost lægger 12 personer hver en gave i en sæk. Gaverne fordeles derefter tilfældigt, så "
   "hver person får præcis én gave.",
   "Hvad er det forventede antal personer, der får deres egen gave?",
   ["1/12", "1", "6", "12/11", "1-1/e"], 2, "3.2", "indicator_expectation")
_q("2008_q07_da", D, "da", 7, 7,
   "Et punkt (X,Y) vælges uniformt i enhedskvadratet [0,1]×[0,1].",
   "Hvad er sandsynligheden for, at X + Y < 1/2?",
   ["1/4", "1/8", "1/2", "1/16", "3/8"], 2, "5.1", "uniform_plane")

# --------------------------------------------------------------------------- 2010 (December)
D = "2010-12-15"
_q("2010_q01_da", D, "da", 1, 1,
   "En fair mønt kastes 400 gange. Lad X betegne antallet af plat.",
   "Brug normalapproksimationen (med halv-korrektion) til at bestemme den omtrentlige sandsynlighed for, at "
   "X ligger mellem 190 og 210 (begge inklusive).",
   ["Φ(1.05)-Φ(-1.05)", "Φ(1)-Φ(-1)", "Φ(0.5)-Φ(-0.5)", "Φ(2.1)-Φ(-2.1)", "Φ(10.5)-Φ(-10.5)"], 1,
   "2.2", "normal_approx_binomial")
_q("2010_q02_da", D, "da", 2, 2,
   "Antallet af trykfejl på en side i en bog antages at være Poissonfordelt med middelværdi 0.5.",
   "Hvad er sandsynligheden for, at en tilfældigt valgt side indeholder mindst 2 trykfejl?",
   ["1-1.5e^{-0.5}", "1-e^{-0.5}", "0.125e^{-0.5}", "1-0.5e^{-0.5}", "e^{-1}"], 1, "3.5", "poisson_pmf")
_q("2010_q03_da", D, "da", 3, 3,
   "De stokastiske variable X og Y har Var(X) = 4, Var(Y) = 9 og korrelationskoefficient ρ(X,Y) = -1/2.",
   "Hvad er variansen af X + 2Y?",
   ["40", "28", "52", "22", "34"], 2, "6.4", "cov_sum")
_q("2010_q04_da", D, "da", 4, 4,
   "Et system består af tre uafhængige komponenter koblet i serie, så systemet svigter, så snart én "
   "komponent svigter. Komponenternes levetider er eksponentialfordelte med rater 1, 2 og 3 (pr. år).",
   "Hvad er den forventede levetid af systemet?",
   ["1/6", "6", "11/6", "1/2", "2"], 1, "4.5", "order_stat_min_exp")
_q("2010_q05_da", D, "da", 5, 5,
   "Fire breve lægges tilfældigt i fire adresserede kuverter, ét brev i hver kuvert.",
   "Hvad er sandsynligheden for, at mindst ét brev kommer i den rigtige kuvert?",
   ["3/8", "5/8", "1/4", "1-1/e", "2/3"], 2, "1.3", "inclusion_exclusion")
_q("2010_q06_da", D, "da", 6, 6,
   "En basketballspiller rammer hvert straffekast med sandsynlighed 0.7, uafhængigt af tidligere kast.",
   "Hvad er sandsynligheden for, at hun først rammer i fjerde forsøg?",
   ["0.0189", "0.7^3·0.3", "0.3^4", "1-0.7^4", "0.0081"], 1, "3.4", "geometric_waiting")
_q("2010_q07_da", D, "da", 7, 7,
   "X og Y er uafhængige og begge uniformt fordelt på (0,1). Lad S = X + Y.",
   "Hvad er tætheden af S i punktet s = 1.5?",
   ["1.5", "0.75", "0.5", "1", "0.25"], 3, "5.4", "convolution")

# --------------------------------------------------------------------------- 2012 (December)
D = "2012-12-17"
_q("2012_q01_da", D, "da", 1, 1,
   "Ventetiden på en bus (i minutter) er eksponentialfordelt med rate λ = 0.2 pr. minut.",
   "Hvad er den forventede ventetid og standardafvigelsen på ventetiden?",
   ["middelværdi 5 og standardafvigelse 5", "middelværdi 0.2 og standardafvigelse 0.2",
    "middelværdi 5 og standardafvigelse 25", "middelværdi 0.2 og standardafvigelse 0.04",
    "middelværdi 5 og standardafvigelse √5"], 1, "4.2", "exp_mean")
_q("2012_q02_da", D, "da", 2, 2,
   "En test for en sjælden sygdom, som 1% af befolkningen har, giver positivt svar hos 95% af de syge og "
   "hos 2% af de raske.",
   "En tilfældigt udvalgt person tester positiv. Hvad er sandsynligheden for, at personen er syg?",
   ["0.95", "0.0095", "95/293", "0.02", "1/2"], 3, "1.5", "bayes")
_q("2012_q03_da", D, "da", 3, 3,
   "Vægten af indholdet i en æske cornflakes er normalfordelt med middelværdi 500 g og standardafvigelse "
   "10 g. Vægten af den tomme emballage er uafhængigt heraf normalfordelt med middelværdi 40 g og "
   "standardafvigelse 5 g.",
   "Hvad er sandsynligheden for, at den samlede vægt af indhold og emballage overstiger 560 g?",
   ["1-Φ(20/√125)", "1-Φ(20/15)", "1-Φ(2)", "Φ(20/√125)", "1-Φ(20/125)"], 1, "5.3", "normal_sum")
_q("2012_q04_da", D, "da", 4, 4,
   "Ved et lotteri er sandsynligheden for gevinst på et lod 1/500. En person køber 1000 lodder.",
   "Brug Poisson-approksimationen til at bestemme sandsynligheden for, at personen ikke vinder noget.",
   ["e^{-2}", "1-e^{-2}", "e^{-1/2}", "2e^{-2}", "e^{-500}"], 1, "2.4", "poisson_approx_binomial")
_q("2012_q05_da", D, "da", 5, 5,
   "Man kaster en fair terning. Hvis terningen viser k, kastes derefter en fair mønt k gange. Lad X være "
   "antallet af krone.",
   "Hvad er E(X)?",
   ["3.5", "3", "1.5", "7/4", "7/12"], 4, "6.2", "conditional_expectation")
_q("2012_q06_da", D, "da", 6, 6,
   "Fra et almindeligt spil kort med 52 kort trækkes en hånd på 5 kort uden tilbagelægning.",
   "Hvad er sandsynligheden for, at hånden indeholder præcis 2 esser?",
   ["C(4,2)C(48,3)/C(52,5)", "C(5,2)(1/13)^2(12/13)^3", "C(4,2)/C(52,5)", "C(48,3)/C(52,5)", "2/13"], 1,
   "2.5", "hypergeometric")
_q("2012_q07_da", D, "da", 7, 7,
   "En stokastisk variabel X har middelværdi 10 og standardafvigelse 2. Fordelingen er i øvrigt ukendt.",
   "Hvad er den bedste nedre grænse, Chebyshevs ulighed giver for P(6 < X < 14)?",
   ["1/4", "3/4", "0.954", "1/2", "8/9"], 2, "3.3", "chebyshev")

# --------------------------------------------------------------------------- 2014 (May)
D = "2014-05-22"
_q("2014_q01_da", D, "da", 1, 1,
   "Tiden, indtil en kunde i et callcenter bliver betjent, er eksponentialfordelt med middelværdi 3 minutter.",
   "En kunde har allerede ventet 5 minutter. Hvad er sandsynligheden for, at kunden skal vente mere end "
   "yderligere 3 minutter?",
   ["e^{-8/3}", "e^{-5/3}", "e^{-1}", "1-e^{-1}", "e^{-3}"], 3, "4.2", "exp_memoryless")
_q("2014_q02_da", D, "da", 2, 2,
   "Jordskælv i en region forekommer ifølge en Poisson-proces med intensitet 2 pr. år.",
   "Hvad er sandsynligheden for, at det tredje jordskælv indtræffer inden for det første år?",
   ["1-5e^{-2}", "(4/3)e^{-2}", "1-e^{-6}", "e^{-2}", "1-3e^{-2}"], 1, "4.2", "poisson_process_waiting")
_q("2014_q03_da", D, "da", 3, 3,
   "En studerende kaster 10 fair terninger uafhængigt og lader S være summen af øjnene.",
   "Hvad er variansen af S?",
   ["35/12", "175/6", "35", "350", "49/4"], 2, "3.3", "var_sum_independent")
_q("2014_q04_da", D, "da", 4, 4,
   "Fem personer vælger uafhængigt hver et tilfældigt tal uniformt i intervallet (0,1).",
   "Hvad er sandsynligheden for, at det største af de fem tal er mindre end 0.8?",
   ["0.8^5", "1-0.2^5", "0.2^5", "1-0.8^5", "0.8"], 1, "4.5", "max_uniform")
_q("2014_q05_da", D, "da", 5, 5,
   "Blandt de studerende på et hold læser 60% matematik, 50% fysik og 30% begge fag.",
   "Hvad er sandsynligheden for, at en tilfældigt valgt studerende hverken læser matematik eller fysik?",
   ["0.1", "0.2", "0.3", "0.4", "0.8"], 2, "1.3", "inclusion_exclusion")
_q("2014_q06_da", D, "da", 6, 6,
   "Ti personer i en elevator står af tilfældigt og uafhængigt af hinanden på en af etagerne 1 til 5.",
   "Hvad er det forventede antal etager, hvor elevatoren stopper?",
   ["5(1-(4/5)^10)", "5(4/5)^10", "2", "10/5", "5-(1/5)^10"], 1, "3.2", "indicator_expectation")
_q("2014_q07_da", D, "da", 7, 7,
   "En levetid T har hazardrate (dødsintensitet) λ(t) = 2t for t > 0.",
   "Hvad er P(T > 1)?",
   ["e^{-2}", "e^{-1}", "1-e^{-1}", "e^{-1/2}", "2e^{-1}"], 2, "4.3", "hazard_rate")

# --------------------------------------------------------------------------- 2016 (December), da + en
D = "2016-12-14"
_q("2016_q01_da", D, "da", 1, 1,
   "Et spamfilter markerer 90% af alle spam-mails og 5% af alle almindelige mails som spam. 20% af alle "
   "mails er spam.",
   "En mail er markeret som spam. Hvad er sandsynligheden for, at den rent faktisk er spam?",
   ["0.9", "9/11", "0.18", "2/11", "0.2"], 2, "1.5", "bayes")
_q("2016_q02_da", D, "da", 2, 2,
   "Et flyselskab ved, at hver passager med sandsynlighed 0.1 udebliver fra sin afgang, uafhængigt af de "
   "øvrige. Selskabet sælger 200 billetter til et fly med 185 pladser.",
   "Bestem ved hjælp af normalapproksimationen sandsynligheden for, at der møder flere passagerer op, end "
   "der er pladser.",
   ["1-Φ(5.5/√18)", "1-Φ(5/√18)", "1-Φ(5.5/18)", "Φ(5.5/√18)", "1-Φ(5.5/√20)"], 1,
   "2.2", "normal_approx_binomial")
_q("2016_q03_da", D, "da", 3, 3,
   "Biler passerer et målepunkt på en landevej ifølge en Poisson-proces med en intensitet på 3 biler pr. "
   "minut.",
   "Hvad er sandsynligheden for, at der ikke passerer nogen biler i et tidsrum på 40 sekunder?",
   ["e^{-3}", "e^{-2}", "1-e^{-2}", "e^{-120}", "2e^{-2}"], 2, "4.2", "poisson_process_count")
_q("2016_q04_da", D, "da", 4, 4,
   "Antallet N af kunder, der besøger en butik på en dag, er Poissonfordelt med middelværdi 50. Hver kunde "
   "køber uafhængigt af de andre en vare med sandsynlighed 0.3.",
   "Hvad er det forventede antal solgte varer på en dag, givet at der kom 40 kunder?",
   ["15", "12", "40", "50", "0.3"], 2, "6.2", "conditional_expectation")
_q("2016_q05_da", D, "da", 5, 5,
   "Lad Z være standard normalfordelt og sæt Y = e^Z.",
   "Hvad er tætheden af Y i et punkt y > 0?",
   ["φ(ln y)/y", "φ(ln y)", "φ(e^y)e^y", "y φ(y)", "φ(√y)/(2√y)"], 1, "4.4", "change_of_variable")
_q("2016_q06_da", D, "da", 6, 6,
   "En urne indeholder 10 kugler, hvoraf 3 er røde. Der udtrækkes 4 kugler med tilbagelægning.",
   "Hvad er sandsynligheden for, at præcis 1 af de udtrukne kugler er rød?",
   ["1/2", "0.4116", "0.3", "0.1029", "0.2401"], 2, "2.1", "binomial_with_replacement")
_q("2016_q07_da", D, "da", 7, 7,
   "En terning kastes gentagne gange, indtil der første gang kommer en sekser.",
   "Hvad er sandsynligheden for, at der skal bruges mere end 5 kast?",
   ["(5/6)^5", "(5/6)^4·(1/6)", "1-(5/6)^5", "(1/6)^5", "5/6"], 1, "3.4", "geometric_waiting")
_q("2016_q08_da", D, "da", 8, 8,
   "Servicetiden for en kunde ved en kasse har middelværdi 2 minutter og standardafvigelse 1 minut. "
   "Servicetiderne for forskellige kunder er uafhængige.",
   "Brug den centrale grænseværdisætning til at bestemme den omtrentlige sandsynlighed for, at 100 kunder "
   "kan betjenes på under 3 timer og 10 minutter.",
   ["Φ(-1)", "Φ(1)", "Φ(-0.1)", "1-Φ(-1)", "Φ(-10)"], 1, "3.3", "clt_sum")
_q("2016_q01_en", D, "en", 1, 1,
   "A spam filter flags 90% of all spam e-mails and 5% of all ordinary e-mails as spam. 20% of all "
   "e-mails are spam.",
   "An e-mail has been flagged as spam. What is the probability that it really is spam?",
   ["0.9", "9/11", "0.18", "2/11", "0.2"], 2, "1.5", "bayes")
_q("2016_q02_en", D, "en", 2, 2,
   "An airline knows that each passenger fails to show up for the departure with probability 0.1, "
   "independently of the others. The airline sells 200 tickets for a flight with 185 seats.",
   "Use the normal approximation to find the probability that more passengers show up than there are seats.",
   ["1-Φ(5.5/√18)", "1-Φ(5/√18)", "1-Φ(5.5/18)", "Φ(5.5/√18)", "1-Φ(5.5/√20)"], 1,
   "2.2", "normal_approx_binomial")
_q("2016_q04_en", D, "en", 4, 4,
   "The number N of customers visiting a shop on a given day is Poisson distributed with mean 50. Each "
   "customer buys an item with probability 0.3, independently of the others.",
   "What is the expected number of items sold on a day, given that 40 customers came?",
   ["15", "12", "40", "50", "0.3"], 2, "6.2", "conditional_expectation")
_q("2016_q07_en", D, "en", 7, 7,
   "A die is rolled repeatedly until the first six appears.",
   "What is the probability that more than 5 rolls are needed?",
   ["(5/6)^5", "(5/6)^4·(1/6)", "1-(5/6)^5", "(1/6)^5", "5/6"], 1, "3.4", "geometric_waiting")

# --------------------------------------------------------------------------- 2019 (December)
D = "2019-12-17"
_LAMP = ("En lampe har to uafhængige pærer A og B. Levetiden af hver pære er eksponentialfordelt med "
         "middelværdi 1000 timer.")
_q("2019_q01_da", D, "da", 1, 1, _LAMP,
   "Hvad er variansen af levetiden for pære A?",
   ["1000", "10^6", "10^{-6}", "500", "2·10^6"], 2, "4.2", "exp_mean")
_q("2019_q02_da", D, "da", 1, 2, _LAMP,
   "Lampen holder op med at virke, så snart den første pære brænder ud. Hvad er den forventede tid, til "
   "lampen holder op med at virke?",
   ["1000", "2000", "500", "1500", "250"], 3, "4.5", "order_stat_min_exp")
_q("2019_q03_da", D, "da", 2, 3,
   "Antallet af mål i en fodboldkamp antages at være Poissonfordelt med middelværdi 2.5.",
   "Hvad er sandsynligheden for, at en kamp ender med højst ét mål?",
   ["e^{-2.5}", "2.5e^{-2.5}", "3.5e^{-2.5}", "1-3.5e^{-2.5}", "1-e^{-2.5}"], 3, "3.5", "poisson_pmf")
_q("2019_q04_da", D, "da", 3, 4,
   "To aktier har dagsafkast X og Y med standardafvigelser 2% og 3% og kovarians Cov(X,Y) = 3 (%²). En "
   "investor placerer halvdelen af sine penge i hver aktie.",
   "Hvad er variansen af porteføljens afkast (X+Y)/2?",
   ["13/4", "19/4", "19/2", "7/4", "25/4"], 2, "6.4", "cov_sum")
_q("2019_q05_da", D, "da", 4, 5,
   "I en klasse med 25 elever er der 10 piger. Der udtrækkes tilfældigt et udvalg på 5 elever uden "
   "tilbagelægning.",
   "Hvad er sandsynligheden for, at udvalget indeholder præcis 3 piger?",
   ["C(10,3)C(15,2)/C(25,5)", "C(5,3)(0.4)^3(0.6)^2", "C(10,3)/C(25,5)", "3/5", "C(15,3)C(10,2)/C(25,5)"], 1,
   "2.5", "hypergeometric")
_q("2019_q06_da", D, "da", 5, 6,
   "Højden X af en far og højden Y af hans voksne søn (i cm) antages bivariat normalfordelt med "
   "middelværdier 178, standardafvigelser 7 og korrelation 0.5.",
   "En far er 192 cm høj. Hvad er den forventede højde af sønnen?",
   ["192", "185", "178", "181.5", "188.5"], 2, "6.5", "bivariate_normal_conditional")
_q("2019_q07_da", D, "da", 6, 7,
   "Et punkt vælges uniformt i en cirkelskive med radius 2 og centrum i origo.",
   "Hvad er sandsynligheden for, at punktets afstand til centrum er mindre end 1?",
   ["1/2", "1/4", "1/π", "1/8", "3/4"], 2, "5.1", "uniform_plane")

# --------------------------------------------------------------------------- 2021 (December), da + en
D = "2021-12-16"
_MOTOR_DA = ("En maskine har to uafhængige motorer. Levetiderne (i år) er eksponentialfordelte med rate 0.5 "
             "for motor 1 og rate 1.5 for motor 2.")
_MOTOR_EN = ("A machine has two independent engines. The lifetimes (in years) are exponentially distributed "
             "with rate 0.5 for engine 1 and rate 1.5 for engine 2.")
_q("2021_q01_da", D, "da", 1, 1, _MOTOR_DA,
   "Motor 1 har kørt i 4 år uden at bryde sammen. Hvad er sandsynligheden for, at den kører mindst 2 år mere?",
   ["e^{-3}", "e^{-1}", "e^{-2}", "1-e^{-1}", "e^{-1/2}"], 2, "4.2", "exp_memoryless")
_q("2021_q02_da", D, "da", 1, 2, _MOTOR_DA,
   "Hvad er sandsynligheden for, at der går mere end 1 år, før den første motor bryder sammen?",
   ["e^{-2}", "e^{-0.5}", "e^{-1.5}", "1-e^{-2}", "e^{-0.75}"], 1, "4.5", "order_stat_min_exp")
_q("2021_q03_da", D, "da", 2, 3,
   "En elevator har en maksimal last på 250 kg. Vægtene af tre tilfældige personer er uafhængige og "
   "normalfordelte med middelværdi 80 kg og standardafvigelse 12 kg.",
   "Hvad er sandsynligheden for, at de tre personers samlede vægt overstiger den maksimale last?",
   ["1-Φ(10/√432)", "1-Φ(10/36)", "1-Φ(10/12)", "Φ(10/√432)", "1-Φ(250/√432)"], 1, "5.3", "normal_sum")
_q("2021_q04_da", D, "da", 3, 4,
   "Meteorer observeres på nattehimlen ifølge en Poisson-proces med intensitet 12 pr. time.",
   "Hvad er sandsynligheden for, at der observeres mindst 2 meteorer på 10 minutter?",
   ["1-3e^{-2}", "1-e^{-2}", "2e^{-2}", "1-13e^{-12}", "3e^{-2}"], 1, "4.2", "poisson_process_count")
_q("2021_q05_da", D, "da", 4, 5,
   "Man kaster 3 fair terninger.",
   "Hvad er sandsynligheden for, at mindst ét af tallene 1 og 2 ikke forekommer blandt de tre øjental?",
   ["31/36", "125/216", "5/36", "1/2", "61/216"], 1, "1.3", "inclusion_exclusion")
_q("2021_q06_da", D, "da", 5, 6,
   "Det daglige antal besøgende på en hjemmeside har middelværdi 1000 og varians 2500.",
   "Hvad er den mindste værdi, Chebyshevs ulighed garanterer for sandsynligheden for, at antallet af "
   "besøgende en given dag ligger strengt mellem 900 og 1100?",
   ["3/4", "1/4", "0.95", "0.975", "1/2"], 1, "3.3", "chebyshev")
_q("2021_q07_da", D, "da", 6, 7,
   "Levetiden T af en vindmølle har hazardrate λ(t) = 3t² (t målt i årtier).",
   "Hvad er overlevelsesfunktionen P(T > t)?",
   ["e^{-3t^2}", "e^{-t^3}", "1-e^{-t^3}", "e^{-6t}", "3t^2 e^{-t^3}"], 2, "4.3", "hazard_rate")
_q("2021_q08_da", D, "da", 7, 8,
   "X og Y er uafhængige og eksponentialfordelte med samme rate λ = 1.",
   "Hvad er tætheden af X + Y i punktet t = 2?",
   ["e^{-2}", "2e^{-2}", "e^{-4}", "4e^{-2}", "1/2"], 2, "5.4", "convolution")
_q("2021_q01_en", D, "en", 1, 1, _MOTOR_EN,
   "Engine 1 has been running for 4 years without breaking down. What is the probability that it runs at "
   "least 2 more years?",
   ["e^{-3}", "e^{-1}", "e^{-2}", "1-e^{-1}", "e^{-1/2}"], 2, "4.2", "exp_memoryless")
_q("2021_q02_en", D, "en", 1, 2, _MOTOR_EN,
   "What is the probability that more than 1 year passes before the first engine breaks down?",
   ["e^{-2}", "e^{-0.5}", "e^{-1.5}", "1-e^{-2}", "e^{-0.75}"], 1, "4.5", "order_stat_min_exp")
_q("2021_q03_en", D, "en", 2, 3,
   "An elevator has a maximum load of 250 kg. The weights of three random persons are independent and "
   "normally distributed with mean 80 kg and standard deviation 12 kg.",
   "What is the probability that the total weight of the three persons exceeds the maximum load?",
   ["1-Φ(10/√432)", "1-Φ(10/36)", "1-Φ(10/12)", "Φ(10/√432)", "1-Φ(250/√432)"], 1, "5.3", "normal_sum")
_q("2021_q04_en", D, "en", 3, 4,
   "Meteors are observed in the night sky according to a Poisson process with rate 12 per hour.",
   "What is the probability that at least 2 meteors are observed in 10 minutes?",
   ["1-3e^{-2}", "1-e^{-2}", "2e^{-2}", "1-13e^{-12}", "3e^{-2}"], 1, "4.2", "poisson_process_count")
_q("2021_q06_en", D, "en", 5, 6,
   "The daily number of visitors to a website has mean 1000 and variance 2500.",
   "What is the smallest value that Chebyshev's inequality guarantees for the probability that the number "
   "of visitors on a given day lies strictly between 900 and 1100?",
   ["3/4", "1/4", "0.95", "0.975", "1/2"], 1, "3.3", "chebyshev")
_q("2021_q07_en", D, "en", 6, 7,
   "The lifetime T of a wind turbine has hazard rate λ(t) = 3t² (t measured in decades).",
   "What is the survival function P(T > t)?",
   ["e^{-3t^2}", "e^{-t^3}", "1-e^{-t^3}", "e^{-6t}", "3t^2 e^{-t^3}"], 2, "4.3", "hazard_rate")

# --------------------------------------------------------------------------- 2024 (December)
D = "2024-12-17"
_q("2024_q01_da", D, "da", 1, 1,
   "Tre ens udseende urner indeholder henholdsvis 2 hvide og 3 sorte kugler, 4 hvide og 1 sort kugle samt "
   "5 hvide kugler. Man vælger en urne tilfældigt og trækker en kugle fra den.",
   "Kuglen er hvid. Hvad er sandsynligheden for, at den blev trukket fra den første urne?",
   ["1/3", "2/5", "2/11", "4/11", "5/11"], 3, "1.5", "bayes")
_q("2024_q02_da", D, "da", 2, 2,
   "Ved et valg stemmer 40% af vælgerne på parti A. I en meningsmåling spørges 600 tilfældigt udvalgte "
   "vælgere.",
   "Find ved normalapproksimation den omtrentlige sandsynlighed for, at højst 225 af de adspurgte vil "
   "stemme på parti A.",
   ["Φ(-14.5/12)", "Φ(-15/12)", "Φ(-14.5/144)", "1-Φ(-14.5/12)", "Φ(-14.5/√240)"], 1,
   "2.2", "normal_approx_binomial")
_q("2024_q03_da", D, "da", 3, 3,
   "Opkald til en vagttelefon ankommer som en Poisson-proces med intensitet 4 pr. time.",
   "Hvad er den forventede ventetid, fra vagten starter, til det femte opkald ankommer?",
   ["5/4 time", "4/5 time", "20 timer", "1/4 time", "5/16 time"], 1, "4.2", "poisson_process_waiting")
_q("2024_q04_da", D, "da", 4, 4,
   "Antallet N af æg, en høne lægger på en uge, har middelværdi 5. Hvert æg klækkes uafhængigt af de "
   "andre med sandsynlighed 0.6. Lad K være antallet af kyllinger.",
   "Hvad er E(K)? (Benyt E(K) = E(E(K | N)).)",
   ["5", "3", "0.6", "2", "3.6"], 2, "6.2", "conditional_expectation")
_q("2024_q05_da", D, "da", 5, 5,
   "Lad X være eksponentialfordelt med rate 1, og sæt Y = √X.",
   "Hvad er tætheden for Y i et punkt y > 0?",
   ["2y e^{-y^2}", "e^{-y^2}", "e^{-√y}/(2√y)", "y e^{-y}", "2e^{-2y}"], 1, "4.4", "change_of_variable")
_q("2024_q06_da", D, "da", 6, 6,
   "En sælger ringer til kunder, og hvert opkald fører uafhængigt af de andre til et salg med "
   "sandsynlighed 0.2.",
   "Hvad er det forventede antal opkald, til og med det første salg?",
   ["4", "5", "0.2", "1.25", "25"], 2, "3.4", "geometric_waiting")
_q("2024_q07_da", D, "da", 7, 7,
   "En fair mønt kastes 20 gange. En ny serie starter hver gang et kast er forskelligt fra det foregående "
   "(det første kast starter også en serie).",
   "Hvad er det forventede antal serier?",
   ["10", "10.5", "20", "9.5", "11"], 2, "3.2", "indicator_expectation")
_q("2024_q08_da", D, "da", 8, 8,
   "En lastbil læsses med 50 kasser. Vægten af hver kasse har middelværdi 20 kg og standardafvigelse 4 kg, "
   "uafhængigt af de øvrige.",
   "Bestem ved hjælp af den centrale grænseværdisætning den omtrentlige sandsynlighed for, at den samlede "
   "vægt overstiger 1050 kg.",
   ["1-Φ(50/(4√50))", "1-Φ(50/200)", "1-Φ(50/4)", "Φ(50/(4√50))", "1-Φ(1/(4√50))"], 1, "3.3", "clt_sum")

# --------------------------------------------------------------------------- 2025 (May)
D = "2025-05-22"
_q("2025_q01_da", D, "da", 1, 1,
   "En fabrik producerer chips, der hver er defekte med sandsynlighed 0.002, uafhængigt af hinanden. En "
   "kunde modtager en kasse med 1500 chips.",
   "Brug Poisson-approksimationen til at finde sandsynligheden for, at kassen indeholder højst 1 defekt chip.",
   ["e^{-3}", "4e^{-3}", "3e^{-3}", "1-4e^{-3}", "1-e^{-3}"], 2, "2.4", "poisson_approx_binomial")
_q("2025_q02_da", D, "da", 2, 2,
   "Lad X og Y være stokastiske variable med Var(X) = 1, Var(Y) = 4 og Cov(X,Y) = 1.",
   "Hvad er korrelationen mellem X + Y og X - Y?",
   ["-3/√21", "3/√21", "-3/5", "0", "-1/2"], 1, "6.4", "cov_sum")
_q("2025_q03_da", D, "da", 3, 3,
   "Tre uafhængige målinger X1, X2, X3 er uniformt fordelte på intervallet (0, 10).",
   "Hvad er den forventede værdi af den største af de tre målinger?",
   ["5", "7.5", "10/3", "2.5", "7"], 2, "4.5", "max_uniform")
_q("2025_q04_da", D, "da", 4, 4,
   "Et kvalitetskontrolhold udtager uden tilbagelægning 6 tilfældige emner fra et parti på 50, hvoraf 5 er "
   "defekte. Partiet accepteres, hvis der ikke er nogen defekte blandt de udtagne.",
   "Hvad er sandsynligheden for, at partiet accepteres?",
   ["C(45,6)/C(50,6)", "(0.9)^6", "1/C(50,6)", "1-C(45,6)/C(50,6)", "0.1^6"], 1, "2.5", "hypergeometric")
_q("2025_q05_da", D, "da", 5, 5,
   "En stokastisk variabel Y har E(Y) = 0 og Var(Y) = 1. Ellers kendes intet til fordelingen.",
   "Hvad er den mindste øvre grænse, som Chebyshevs ulighed giver for P(|Y| ≥ 3)?",
   ["1/3", "1/9", "0.0027", "8/9", "1/6"], 2, "3.3", "chebyshev")
_q("2025_q06_da", D, "da", 6, 6,
   "Karaktererne X i matematik og Y i fysik er bivariat normalfordelte med E(X) = E(Y) = 7, "
   "SD(X) = SD(Y) = 2 og korrelation 0.6.",
   "Hvad er den betingede varians af Y givet X = 10?",
   ["2.56", "4", "1.6", "0.64", "1.44"], 1, "6.5", "bivariate_normal_conditional")

QUESTION_BY_KEY: dict[str, dict] = {q["key"]: q for q in QUESTIONS}


def cluster(method: str, language: str | None = None) -> list[str]:
    """Keys of all questions solved by ``method`` (optionally one language)."""
    return [q["key"] for q in QUESTIONS if q["method"] == method and (language is None or q["language"] == language)]


METHODS: dict[str, list[str]] = defaultdict(list)
for _x in QUESTIONS:
    METHODS[_x["method"]].append(_x["key"])
METHODS = dict(METHODS)

# Pairs of methods whose questions share vocabulary but are solved differently.
DECOYS: list[tuple[str, str]] = [
    ("exp_memoryless", "exp_mean"),
    ("exp_mean", "order_stat_min_exp"),              # same problem text in 2019
    ("exp_memoryless", "order_stat_min_exp"),        # same problem text in 2021
    ("normal_sum", "normal_approx_binomial"),
    ("clt_sum", "normal_approx_binomial"),
    ("poisson_pmf", "poisson_process_waiting"),
    ("poisson_process_count", "poisson_process_waiting"),
    ("poisson_approx_binomial", "poisson_pmf"),
    ("hypergeometric", "binomial_with_replacement"),  # identical numbers 2008 vs 2016
    ("cov_sum", "var_sum_independent"),
    ("max_uniform", "order_stat_min_exp"),
]

# --------------------------------------------------------------------------- pages
# Each page: key, doc (filename; pages with the same doc share one source_document), page_no,
# kind, language, topic, text.
PAGES: list[dict] = [
    {"key": "sol_exp_memoryless", "doc": "losn22_05_14.pdf", "page_no": 1, "kind": "exam_solution",
     "language": "da", "topic": "4.2",
     "text": "Løsning til Spørgsmål 1. Eksponentialfordelingen er hukommelsesløs: P(T > s + t | T > s) = "
             "P(T > t). Ventetiden der allerede er gået er derfor ligegyldig, og med middelværdi 3 fås "
             "P(T > 3) = e^{-3/3} = e^{-1}. Svar 3."},
    {"key": "sol_poisson_waiting", "doc": "losn22_05_14.pdf", "page_no": 2, "kind": "exam_solution",
     "language": "da", "topic": "4.2",
     "text": "Løsning til Spørgsmål 2. Ventetiden til den r'te hændelse i en Poisson-proces er "
             "gammafordelt med parametre r og λ. Det tredje jordskælv indtræffer inden tid 1 netop hvis "
             "N(1) ≥ 3, så sandsynligheden er 1 - e^{-2}(1 + 2 + 2) = 1 - 5e^{-2}."},
    {"key": "sol_max_uniform", "doc": "losn22_05_14.pdf", "page_no": 3, "kind": "exam_solution",
     "language": "da", "topic": "4.5",
     "text": "Løsning til Spørgsmål 4. Maksimum af uafhængige variable: P(max ≤ x) = P(X1 ≤ x)···P(Xn ≤ x). "
             "For fem uniforme tal fås 0.8^5. Bemærk forskellen til minimum, hvor man bruger "
             "P(min > x) = P(X1 > x)···P(Xn > x)."},
    {"key": "sol_bayes_spam", "doc": "losn14_12_16.pdf", "page_no": 1, "kind": "exam_solution",
     "language": "da", "topic": "1.5",
     "text": "Løsning til Spørgsmål 1. Bayes' formel: P(spam | markeret) = 0.9·0.2 / (0.9·0.2 + 0.05·0.8) "
             "= 0.18/0.22 = 9/11. Nævneren er loven om total sandsynlighed."},
    {"key": "sol_normal_approx", "doc": "losn14_12_16.pdf", "page_no": 2, "kind": "exam_solution",
     "language": "da", "topic": "2.2",
     "text": "Løsning til Spørgsmål 2. Antallet af fremmødte er binomialfordelt Bin(200, 0.9) med "
             "middelværdi 180 og varians 18. Normalapproksimation med halv-korrektion giver "
             "P(X ≥ 186) ≈ 1 - Φ((185.5 - 180)/√18)."},
    {"key": "sol_min_exp", "doc": "losn16_12_21.pdf", "page_no": 1, "kind": "exam_solution",
     "language": "da", "topic": "4.5",
     "text": "Løsning til Spørgsmål 2. Minimum af uafhængige eksponentialfordelte levetider er igen "
             "eksponentialfordelt med rate lig summen af raterne: 0.5 + 1.5 = 2. Derfor P(min > 1) = e^{-2}."},
    {"key": "sol_chebyshev_en", "doc": "losn16_12_21.pdf", "page_no": 2, "kind": "exam_solution",
     "language": "en", "topic": "3.3",
     "text": "Solution to Question 6. Chebyshev's inequality: P(|X - μ| ≥ kσ) ≤ 1/k². Here σ = 50 and the "
             "interval is μ ± 2σ, so the probability is at least 1 - 1/4 = 3/4."},
    {"key": "slide_poisson_process", "doc": "slide6.pdf", "page_no": 4, "kind": "slides", "language": "en",
     "topic": "4.2",
     "text": "Poisson process with rate λ. The number of arrivals N(t) in an interval of length t is "
             "Poisson(λt). Inter-arrival times are independent Exponential(λ). The waiting time until the "
             "r-th arrival has the Gamma(r, λ) distribution with mean r/λ."},
    {"key": "slide_memoryless", "doc": "slide6.pdf", "page_no": 5, "kind": "slides", "language": "en",
     "topic": "4.2",
     "text": "Memoryless property. If T ~ Exponential(λ) then P(T > s + t | T > s) = e^{-λt} = P(T > t). "
             "The exponential distribution is the only continuous distribution with this property. "
             "Mean 1/λ, variance 1/λ²."},
    {"key": "slide_change_variable", "doc": "slide6.pdf", "page_no": 9, "kind": "slides", "language": "en",
     "topic": "4.4",
     "text": "Change of variable. If Y = g(X) with g strictly monotone and differentiable, then "
             "f_Y(y) = f_X(x) / |g'(x)| where x = g^{-1}(y). Example: Y = -2 ln U is exponential with rate 1/2."},
    {"key": "slide_covariance", "doc": "slide11.pdf", "page_no": 3, "kind": "slides", "language": "en",
     "topic": "6.4",
     "text": "Variance of a sum: Var(X + Y) = Var(X) + Var(Y) + 2 Cov(X, Y). Covariance is bilinear: "
             "Cov(aX + bY, Z) = a Cov(X, Z) + b Cov(Y, Z). Correlation ρ = Cov(X,Y)/(SD(X) SD(Y))."},
    {"key": "notes_hypergeometric", "doc": "noter_kapitel2.pdf", "page_no": 1, "kind": "textbook_notes",
     "language": "da", "topic": "2.5",
     "text": "Stikprøver uden tilbagelægning. Udtages n emner fra en population med G gode og B dårlige, er "
             "antallet af gode hypergeometrisk fordelt: P(g) = C(G,g)C(B,n-g)/C(G+B,n). Med tilbagelægning "
             "bliver antallet i stedet binomialfordelt."},
    {"key": "notes_inclusion_exclusion", "doc": "noter_kapitel1.pdf", "page_no": 1, "kind": "textbook_notes",
     "language": "da", "topic": "1.3",
     "text": "Inklusions-eksklusionsformlen: P(A ∪ B) = P(A) + P(B) - P(AB), og for tre hændelser "
             "P(A ∪ B ∪ C) = P(A) + P(B) + P(C) - P(AB) - P(AC) - P(BC) + P(ABC). Bruges fx til sandsynligheden "
             "for at mindst ét brev havner i den rigtige kuvert."},
    {"key": "notes_geometric", "doc": "noter_kapitel3.pdf", "page_no": 1, "kind": "textbook_notes",
     "language": "da", "topic": "3.4",
     "text": "Den geometriske fordeling beskriver antallet af forsøg til og med første succes: "
             "P(N = k) = (1-p)^{k-1} p, E(N) = 1/p og P(N > k) = (1-p)^k."},
    {"key": "notes_conditional_expectation", "doc": "noter_kapitel6.pdf", "page_no": 1,
     "kind": "textbook_notes", "language": "en", "topic": "6.2",
     "text": "Rule of average conditional expectations: E(Y) = E(E(Y | X)). If N items each succeed with "
             "probability p, then E(K | N) = Np and E(K) = p E(N)."},
]

# --------------------------------------------------------------------------- eval queries


def _pdfify(key: str, *, drop_letters: bool = False, footer: str | None = "Fortsæt på side 3",
            options: bool = True) -> str:
    """Render a question as if copied from a LaTeX-made exam PDF."""
    q = QUESTION_BY_KEY[key]
    head = ("Opgave", "Spørgsmål") if q["language"] == "da" else ("Problem", "Question")
    text = f"{head[0]} {q['problem_no']}\n{q['problem_text']}\n{head[1]} {q['question_no']}\n{q['stem_text']}\n"
    if options:
        text += "\n".join(f"{i} 2 {o}" for i, o in enumerate(q["options"], start=1)) + "\n"
    if footer:
        text += footer + "\n"
    if drop_letters:  # font without æøå glyphs: the letters simply vanish
        text = re.sub("[æøåÆØÅ]", "", text)
    text = re.sub(r"[λρΦφπμσ]", "", text)                           # Greek letters lost
    text = re.sub(r"(?<!\^\{)(?<!\()\b(\d+)/(\d+)\b", r"\1\n\2", text, count=2)  # stacked fractions
    text = text.replace("fi", "ﬁ").replace("fl", "ﬂ")
    # alternate the two ring encodings of å
    parts = text.split("å")
    text = "".join(p + (("˚a" if i % 2 == 0 else "a˚") if i < len(parts) - 1 else "") for i, p in enumerate(parts))
    # hyphenate the first long word
    text = re.sub(r"\b(\w{5})(\w{5,})\b", r"\1-\n\2", text, count=1)
    return text


EVAL_QUERIES: list[dict] = [
    # ---- pasted: exact question copied out of the PDF, with extraction artefacts
    {"kind": "pasted", "query": _pdfify("2008_q02_da"), "expected_keys": ["2008_q02_da"]},
    {"kind": "pasted", "query": _pdfify("2010_q01_da"), "expected_keys": ["2010_q01_da"]},
    {"kind": "pasted", "query": _pdfify("2012_q02_da", footer="Fortsæt på side 2"), "expected_keys": ["2012_q02_da"]},
    {"kind": "pasted", "query": _pdfify("2014_q02_da", drop_letters=True), "expected_keys": ["2014_q02_da"]},
    {"kind": "pasted", "query": _pdfify("2016_q06_da"), "expected_keys": ["2016_q06_da"]},
    {"kind": "pasted", "query": _pdfify("2019_q02_da", options=False), "expected_keys": ["2019_q02_da"]},
    {"kind": "pasted", "query": _pdfify("2021_q04_da", drop_letters=True), "expected_keys": ["2021_q04_da"]},
    {"kind": "pasted", "query": _pdfify("2024_q05_da", footer="Fortsæt på side 5"), "expected_keys": ["2024_q05_da"]},
    {"kind": "pasted", "query": _pdfify("2025_q04_da", footer=None), "expected_keys": ["2025_q04_da"]},
    {"kind": "pasted", "query": _pdfify("2021_q06_en", footer="Continue on page 4"), "expected_keys": ["2021_q06_en"]},
    # ---- paraphrase: a NEW question resembling old ones (different story/numbers); expect the method cluster
    {"kind": "paraphrase",
     "query": "En printer har en levetid der er eksponentialfordelt med middelværdi 6 år. Printeren har "
              "allerede virket i 2 år. Hvad er sandsynligheden for at den virker i mindst 3 år til?",
     "expected_keys": cluster("exp_memoryless", "da")},
    {"kind": "paraphrase",
     "query": "Et alarmsystem udløses af en indbrudstyv med sandsynlighed 0.99 og falsk med sandsynlighed 0.01. "
              "Kun 0.1% af nætterne er der indbrud. Alarmen går. Hvad er sandsynligheden for indbrud?",
     "expected_keys": cluster("bayes", "da")},
    {"kind": "paraphrase",
     "query": "En terning kastes 720 gange. Brug normalapproksimationen til at finde sandsynligheden for at "
              "antallet af seksere er mindst 130.",
     "expected_keys": cluster("normal_approx_binomial", "da")},
    {"kind": "paraphrase",
     "query": "Taxaer kommer forbi et hjørne som en Poisson-proces med intensitet 10 pr. time. Hvad er "
              "sandsynligheden for præcis 3 taxaer på 12 minutter?",
     "expected_keys": cluster("poisson_process_count", "da")},
    {"kind": "paraphrase",
     "query": "Hvad er variansen af 3X - Y når Var(X) = 2, Var(Y) = 5 og korrelationen mellem X og Y er 0.4?",
     "expected_keys": cluster("cov_sum", "da")},
    {"kind": "paraphrase",
     "query": "Fire batterier med uafhængige eksponentialfordelte levetider med rate 0.25 sidder i serie. "
              "Hvad er den forventede tid til det første batteri svigter?",
     "expected_keys": cluster("order_stat_min_exp", "da")},
    {"kind": "paraphrase",
     "query": "Lad U være uniform på (0,1) og Y = U^2. Find tætheden af Y.",
     "expected_keys": cluster("change_of_variable", "da")},
    {"kind": "paraphrase",
     "query": "En pose med 20 slik, hvoraf 6 er lakrids. Man tager 5 stykker uden tilbagelægning. Hvad er "
              "sandsynligheden for præcis 2 lakrids?",
     "expected_keys": cluster("hypergeometric", "da")},
    {"kind": "paraphrase",
     "query": "En spiller rammer plet med sandsynlighed 0.25 i hvert skud. Hvad er det forventede antal skud "
              "til og med første plet?",
     "expected_keys": cluster("geometric_waiting", "da")},
    {"kind": "paraphrase",
     "query": "Køretiden har middelværdi 30 og standardafvigelse 5. Hvad siger Chebyshevs ulighed om "
              "sandsynligheden for at køretiden afviger mere end 10 fra middelværdien?",
     "expected_keys": cluster("chebyshev", "da")},
    {"kind": "paraphrase",
     "query": "30 studerende afleverer hver en opgave, som fordeles tilfældigt til retning blandt dem. Hvad er "
              "det forventede antal der får deres egen opgave?",
     "expected_keys": cluster("indicator_expectation", "da")},
    {"kind": "paraphrase",
     "query": "Antallet af emails en dag har middelværdi 40, og hver email er spam med sandsynlighed 0.25 "
              "uafhængigt. Hvad er det forventede antal spam-mails givet antallet af emails?",
     "expected_keys": cluster("conditional_expectation", "da")},
    # ---- cross_lang: English query, Danish-only (or Danish-first) cluster
    {"kind": "cross_lang",
     "query": "A box holds 12 fuses, 4 of them defective. Three fuses are drawn at random without replacement. "
              "What is the probability that exactly one is defective?",
     "expected_keys": cluster("hypergeometric", "da")},
    {"kind": "cross_lang",
     "query": "A component has an exponential lifetime with mean 5 years. Given that it has already worked for "
              "2 years, what is the probability that it works at least 1 more year?",
     "expected_keys": cluster("exp_memoryless")},
    {"kind": "cross_lang",
     "query": "Three letters are put at random into three addressed envelopes. What is the probability that at "
              "least one letter ends up in the correct envelope?",
     "expected_keys": cluster("inclusion_exclusion", "da")},
    {"kind": "cross_lang",
     "query": "A test for a rare disease affecting 2% of the population is positive for 90% of the sick and "
              "for 5% of the healthy. Given a positive test, what is the probability of being sick?",
     "expected_keys": cluster("bayes")},
    {"kind": "cross_lang",
     "query": "Hazard rate lambda(t) = 4t^3. Find the survival function P(T > t).",
     "expected_keys": cluster("hazard_rate")},
    {"kind": "cross_lang",
     "query": "Earthquakes occur as a Poisson process with rate 3 per year. What is the expected waiting time "
              "until the fourth earthquake?",
     "expected_keys": cluster("poisson_process_waiting", "da")},
    # ---- short: a few typed keywords that occur verbatim in the questions
    {"kind": "short", "query": "Chebyshevs ulighed", "expected_keys": cluster("chebyshev", "da")},
    {"kind": "short", "query": "hazardrate", "expected_keys": cluster("hazard_rate", "da")},
    {"kind": "short", "query": "bivariat normalfordelt", "expected_keys": cluster("bivariate_normal_conditional")},
    {"kind": "short", "query": "centrale grænseværdisætning", "expected_keys": cluster("clt_sum")},
    {"kind": "short", "query": "Poisson-approksimationen", "expected_keys": cluster("poisson_approx_binomial")},
    {"kind": "short", "query": "uniformt cirkelskive", "expected_keys": ["2019_q07_da"]},
    # ---- decoy: shared vocabulary, different method; expected must outrank not_expected
    {"kind": "decoy",
     "query": "Levetiden er eksponentialfordelt med middelværdi 10 timer. Pæren har allerede lyst i 5 timer. "
              "Hvad er sandsynligheden for at den lyser mindst 10 timer mere?",
     "expected_keys": cluster("exp_memoryless", "da"), "not_expected_keys": cluster("exp_mean")},
    {"kind": "decoy",
     "query": "Ventetiden er eksponentialfordelt med rate 3. Find middelværdien og variansen af ventetiden.",
     "expected_keys": cluster("exp_mean"), "not_expected_keys": cluster("exp_memoryless", "da")},
    {"kind": "decoy",
     "query": "To uafhængige normalfordelte vægte med middelværdi 100 og 50 og standardafvigelse 6 og 8. "
              "Sandsynligheden for at den samlede vægt overstiger 160?",
     "expected_keys": cluster("normal_sum", "da"),
     "not_expected_keys": cluster("normal_approx_binomial", "da") + cluster("clt_sum")},
    {"kind": "decoy",
     "query": "En mønt kastes 300 gange. Brug normalapproksimation til binomialfordelingen til at finde "
              "sandsynligheden for mindst 160 plat.",
     "expected_keys": cluster("normal_approx_binomial", "da"),
     "not_expected_keys": cluster("normal_sum", "da") + cluster("clt_sum")},
    {"kind": "decoy",
     "query": "Opkald ankommer som en Poisson-proces med intensitet 5 pr. time. Hvad er den forventede "
              "ventetid til det tredje opkald?",
     "expected_keys": cluster("poisson_process_waiting"),
     "not_expected_keys": cluster("poisson_process_count", "da") + cluster("poisson_pmf")},
    {"kind": "decoy",
     "query": "Fra en kasse med 10 sikringer, hvoraf 3 er defekte, udtrækkes 4 med tilbagelægning. Hvad er "
              "sandsynligheden for præcis 1 defekt?",
     "expected_keys": cluster("binomial_with_replacement"), "not_expected_keys": ["2008_q05_da"]},
    {"kind": "decoy",
     "query": "Variansen af summen X + Y når X og Y er korrelerede med kovarians Cov(X,Y) = 2.",
     "expected_keys": cluster("cov_sum"), "not_expected_keys": cluster("var_sum_independent")},
    {"kind": "decoy",
     "query": "Fire uafhængige tal uniformt fordelt på (0,1). Hvad er sandsynligheden for at det største "
              "tal er mindre end 0.9?",
     "expected_keys": cluster("max_uniform"), "not_expected_keys": cluster("order_stat_min_exp", "da")},
]

# --------------------------------------------------------------------------- build_db


class CorpusIds(dict):
    """question key -> question.id (the dict itself), plus ``pages``: page key -> page.id."""

    def __init__(self, questions: dict[str, int], pages: dict[str, int]):
        super().__init__(questions)
        self.questions = questions
        self.pages = pages


def _sha(name: str) -> str:
    return hashlib.sha256(f"synthetic-corpus:{name}".encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _insert_document(conn: sqlite3.Connection, meta: DocMeta, page_count: int) -> int:
    cur = conn.execute(
        """INSERT INTO source_document(sha256, original_filename, url, category, kind, language,
               academic_year, exam_date, identifier, pitman_ref, week, source_priority, is_official,
               page_count, text_status, imported_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (_sha(meta.name), meta.name, None, meta.category, meta.kind, meta.language, meta.academic_year,
         meta.exam_key, meta.identifier, meta.pitman_ref, meta.week, meta.source_priority,
         int(meta.is_official), page_count, "full", _now()),
    )
    return int(cur.lastrowid)


def _insert_page(conn: sqlite3.Connection, doc_id: int, page_no: int, raw: str) -> int:
    text = fix_pdf_artifacts(raw)
    cur = conn.execute(
        "INSERT INTO page(document_id, page_no, text, text_method, char_count) VALUES (?,?,?,?,?)",
        (doc_id, page_no, text, "manual", len(text.strip())),
    )
    conn.execute("INSERT INTO page_fts(rowid, text) VALUES (?,?)", (cur.lastrowid, for_search(text)))
    return int(cur.lastrowid)


def _exam_filename(date: str, lang: str, prefix: str | None = None) -> str:
    y, m, d = date.split("-")
    prefix = prefix or ("eks" if lang == "da" else "exam")
    return f"{prefix}{d}_{m}_{y[2:]}.pdf"


def _page_meta(doc: str, kind: str, language: str) -> DocMeta:
    meta = classify(doc)
    if meta.kind == "other":  # e.g. textbook notes have no course naming convention
        meta = DocMeta(doc, "Textbook notes", kind, PRIORITY["lecture"], language, None, None, doc)
    meta.language = meta.language or language
    return meta


def _topic_id(conn: sqlite3.Connection, code: str) -> int:
    row = conn.execute("SELECT id FROM topic WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise KeyError(f"topic code {code!r} not in taxonomy")
    return int(row[0])


def build_db(conn: sqlite3.Connection) -> CorpusIds:
    """Insert the whole corpus into a migrated connection (see module docstring)."""
    qids: dict[str, int] = {}
    pids: dict[str, int] = {}
    with conn:
        # exams: one document per (date, language), one page per problem, as the importer would index it
        by_paper: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for q in QUESTIONS:
            by_paper[(q["exam_date"], q["language"])].append(q)
        for (date, lang), qs in sorted(by_paper.items()):
            exam_id = ensure_exam(conn, date)
            problems: dict[int, list[dict]] = defaultdict(list)
            for q in qs:
                problems[q["problem_no"]].append(q)
            head = ("Opgave", "Spørgsmål") if lang == "da" else ("Problem", "Question")
            meta = classify(_exam_filename(date, lang))
            doc_id = _insert_document(conn, meta, len(problems) + 1)
            _insert_page(conn, doc_id, 1, f"Skriftlig prøve {date}\nKursus 02405 Sandsynlighedsregning")
            for page_no, (pno, pqs) in enumerate(sorted(problems.items()), start=2):
                body = [f"{head[0]} {pno}", pqs[0]["problem_text"]]
                for q in pqs:
                    body += [f"{head[1]} {q['question_no']}", q["stem_text"]]
                    body += [f"{i} 2 {o}" for i, o in enumerate(q["options"], start=1)]
                _insert_page(conn, doc_id, page_no, "\n".join(body))
                for q in pqs:
                    cur = conn.execute(
                        """INSERT INTO question(exam_id, document_id, language, question_no, problem_no,
                               problem_text, stem_text, page_start, page_end, parse_ok)
                           VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (exam_id, doc_id, lang, q["question_no"], q["problem_no"], q["problem_text"],
                         q["stem_text"], page_no, page_no, 1),
                    )
                    qid = int(cur.lastrowid)
                    conn.executemany(
                        "INSERT INTO answer_option(question_id, option_no, text) VALUES (?,?,?)",
                        [(qid, i, o) for i, o in enumerate(q["options"], start=1)],
                    )
                    conn.execute(
                        "INSERT INTO question_fts(rowid, problem_text, stem_text, options_text) VALUES (?,?,?,?)",
                        (qid, for_search(q["problem_text"]), for_search(q["stem_text"]),
                         for_search(" ".join(q["options"]))),
                    )
                    conn.execute(
                        """INSERT INTO classification(target_type, target_id, topic_id, role, method,
                               confidence, reviewed) VALUES ('question', ?, ?, 'primary', 'manual', 1.0, 1)""",
                        (qid, _topic_id(conn, q["topic"])),
                    )
                    qids[q["key"]] = qid
        # answer keys: one per exam date (answers are per question number, not per language)
        by_date: dict[str, dict[int, int]] = defaultdict(dict)
        for q in QUESTIONS:
            by_date[q["exam_date"]][q["question_no"]] = q["answer"]
        for date, answers in sorted(by_date.items()):
            exam_id = ensure_exam(conn, date)
            meta = classify(_exam_filename(date, "da", "kort"))
            doc_id = _insert_document(conn, meta, 1)
            line = " ".join(f"{n}:{a}" for n, a in sorted(answers.items()))
            _insert_page(conn, doc_id, 1, f"Svar\n{line}")
            for n, a in sorted(answers.items()):
                conn.execute(
                    """INSERT INTO official_answer(exam_id, question_no, option_no, pct_correct, document_id,
                           page_no, excerpt, provenance) VALUES (?,?,?,?,?,?,?,?)""",
                    (exam_id, n, a, None, doc_id, 1, f"Spørgsmål {n} svar {a}", "official_answer_key"),
                )
        # study pages
        by_doc: dict[str, list[dict]] = defaultdict(list)
        for p in PAGES:
            by_doc[p["doc"]].append(p)
        for doc, pages in by_doc.items():
            meta = _page_meta(doc, pages[0]["kind"], pages[0]["language"])
            doc_id = _insert_document(conn, meta, max(p["page_no"] for p in pages))
            for p in sorted(pages, key=lambda p: p["page_no"]):
                pids[p["key"]] = _insert_page(conn, doc_id, p["page_no"], p["text"])
                conn.execute(
                    """INSERT OR IGNORE INTO classification(target_type, target_id, topic_id, role, method,
                           confidence, reviewed) VALUES ('document', ?, ?, 'primary', 'manual', 1.0, 1)""",
                    (doc_id, _topic_id(conn, p["topic"])),
                )
    return CorpusIds(qids, pids)


def page_ids(conn: sqlite3.Connection) -> dict[str, int]:
    """page key -> page.id for a database filled by ``build_db``."""
    out: dict[str, int] = {}
    for p in PAGES:
        row = conn.execute(
            """SELECT p.id FROM page p JOIN source_document d ON d.id = p.document_id
               WHERE d.original_filename = ? AND p.page_no = ?""", (p["doc"], p["page_no"])
        ).fetchone()
        if row:
            out[p["key"]] = int(row[0])
    return out


def question_ids(conn: sqlite3.Connection) -> dict[str, int]:
    """question key -> question.id for a database filled by ``build_db``."""
    out: dict[str, int] = {}
    for q in QUESTIONS:
        row = conn.execute(
            """SELECT qu.id FROM question qu JOIN exam e ON e.id = qu.exam_id
               WHERE e.exam_date = ? AND qu.language = ? AND qu.question_no = ?""",
            (q["exam_date"], q["language"], q["question_no"]),
        ).fetchone()
        if row:
            out[q["key"]] = int(row[0])
    return out


def corpus_conn(tmp_path):
    """Convenience: a fresh migrated connection with the corpus loaded -> (conn, CorpusIds)."""
    from dtu02405.db import connect

    conn = connect(tmp_path / "corpus.sqlite3")
    return conn, build_db(conn)
