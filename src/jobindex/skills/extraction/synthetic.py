"""Synthetic V1 labelled set: dictionary + deterministic generator.

Gate 2 uses authorized dictionary data and synthetic descriptions only
(M23: 0 classes permitted for real capture/derivation/retention today).
Everything here is synthetic and labelled as such; synthetic results
are simulated evidence, never production V1 evidence.

The synthetic dictionary exercises every match type and the W5 alias
ambiguity dispositions (CURATION_PLAN section 3.2): bare ``go``/``c``/
``r`` are stoplisted (no alias row), ``Go``/``R`` are
``exact_case_sensitive`` plus context, watchlist forms are
``context_required``, and ``java`` never matches inside ``javascript``
(token-boundary matching).
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

from jobindex.skills.extraction.dictionary import AliasRecord, ContextRule, MatchType

GENERATOR_SEED = 20261208
GENERATOR_VERSION = "t2-synthetic-1"

SKILLS: dict[int, str] = {
    1: "Python", 2: "Java", 3: "JavaScript", 4: "Go", 5: "C", 6: "C++",
    7: "C#", 8: ".NET", 9: "R", 10: "Rust", 11: "Swift", 12: "Ruby",
    13: "SQL", 14: "PostgreSQL", 15: "Kubernetes", 16: "Docker",
    17: "React", 18: "Angular", 19: "Node.js", 20: "Spring Boot",
    21: "Apache Spark", 22: "Kafka", 23: "Excel", 24: "Word",
    25: "Machine Learning", 26: "TypeScript", 27: "AWS", 28: "Git",
    29: "Linux", 30: "Bash", 31: "HTML", 32: "CSS", 33: "Django",
    34: "Flask", 35: "pandas", 36: "Data Analysis",
    37: "Project Management", 38: "Communication", 39: "Slack",
    40: "Microsoft Teams",
}

_PROG = frozenset({
    "programming", "language", "developer", "development", "software",
    "backend", "engineer", "engineering", "api", "code", "coding",
    "experience", "kenntnisse", "erfahrung", "programmierung",
    "ervaring", "kennis", "microservices", "systems", "applications",
    "knowledge", "proficiency", "skills", "strong", "solid", "hands",
    "worked", "production", "modern", "tooling", "required",
})
_STATS = frozenset({
    "statistical", "statistics", "data", "analysis", "rstudio", "ggplot",
    "modeling", "modelling", "analytics", "statistik", "datenanalyse",
    "statistiek", "analyse",
})
_OFFICE = frozenset({
    "microsoft", "office", "spreadsheet", "spreadsheets", "document",
    "documents", "reports", "reporting", "tabellen", "documenten",
})
_WEB = frozenset({
    "javascript", "frontend", "web", "ui", "components", "typescript",
    "developer", "development", "experience", "ervaring", "erfahrung",
    "knowledge", "proficiency", "skills", "strong", "solid", "hands",
    "worked", "production", "modern", "tooling", "required",
})


_REQ_VOCAB = frozenset({
    "experience", "knowledge", "proficiency", "skills", "strong", "solid",
    "hands", "worked", "production", "modern", "tooling", "required",
    "erfahrung", "kenntnisse", "ervaring", "kennis", "vereist",
    "erforderlich", "gute", "goede",
})


def _ctx(neighbours: frozenset[str], **kw: bool) -> ContextRule:
    return ContextRule(neighbours=neighbours | _REQ_VOCAB, window=6, **kw)


def build_synthetic_dictionary(dictionary_version: int = 1) -> list[AliasRecord]:
    """The synthetic alias set (stands in for T1 dictionary data).

    Dictionary v2 (C4) mirrors the v2 handoff for the ``python``
    tech-neighbour rule: co-occurrence with an unambiguous technology
    skill satisfies it (``any_tech_skill``). All other records are
    identical across versions; v1 output is unchanged.
    """
    t, n, c, x = (
        MatchType.TOKEN, MatchType.NGRAM,
        MatchType.CONTEXT_REQUIRED, MatchType.EXACT_CASE_SENSITIVE,
    )
    records = [
        AliasRecord(1, "python", c, _ctx(_PROG | {"django", "flask", "pandas",
            "script", "scripting", "data", "machine"},
            any_tech_skill=dictionary_version >= 2), allow_version_suffix=True),
        AliasRecord(2, "java", t, allow_version_suffix=True),
        AliasRecord(3, "javascript", t),
        AliasRecord(3, "java script", n),
        AliasRecord(3, "js", c, _ctx(_WEB | {"node", "react"})),
        AliasRecord(4, "Go", x, _ctx(_PROG | {"golang", "concurrent", "goroutines"},
            reject_sentence_initial_capital=True)),
        AliasRecord(4, "golang", t),
        AliasRecord(5, "c programming", n),
        AliasRecord(5, "c language", n),
        AliasRecord(5, "c c++", n),
        AliasRecord(6, "c++", t, allow_version_suffix=True),
        AliasRecord(7, "c#", t),
        AliasRecord(7, "c sharp", n),
        AliasRecord(8, ".net", t),
        AliasRecord(8, "dotnet", t),
        AliasRecord(8, "dot net", n),
        AliasRecord(8, "asp.net", t),
        AliasRecord(9, "R", x, _ctx(_STATS, reject_sentence_initial_capital=True)),
        AliasRecord(9, "rstudio", t),
        AliasRecord(9, "r programming", n),
        AliasRecord(9, "r studio", n),
        AliasRecord(10, "rust", c, _ctx(_PROG | {"cargo", "systems"})),
        AliasRecord(11, "swift", c, _ctx(frozenset(
            {"ios", "mobile", "apple", "app", "developer", "experience"}))),
        AliasRecord(12, "ruby", c, _ctx(_PROG | {"rails", "web"})),
        AliasRecord(13, "sql", t),
        AliasRecord(14, "postgresql", t),
        AliasRecord(14, "postgres", t),
        AliasRecord(15, "kubernetes", t),
        AliasRecord(15, "k8s", t),
        AliasRecord(16, "docker", t),
        AliasRecord(17, "react", c, _ctx(_WEB | {"react.js"})),
        AliasRecord(17, "react.js", t),
        AliasRecord(18, "angular", c, _ctx(_WEB)),
        AliasRecord(19, "node.js", t),
        AliasRecord(19, "nodejs", t),
        AliasRecord(19, "node", c, _ctx(frozenset(
            {"javascript", "backend", "api", "server", "npm", "experience"}))),
        AliasRecord(20, "spring boot", n),
        AliasRecord(20, "spring", c, _ctx(frozenset(
            {"java", "backend", "framework", "boot", "microservices"}))),
        AliasRecord(21, "apache spark", n),
        AliasRecord(21, "spark", c, _ctx(frozenset(
            {"data", "apache", "etl", "pyspark", "big", "experience"}))),
        AliasRecord(22, "kafka", c, _ctx(frozenset(
            {"streaming", "apache", "events", "data", "messaging"}))),
        AliasRecord(23, "excel", c, _ctx(_OFFICE | {"experience", "kenntnisse", "kennis"})),
        AliasRecord(23, "microsoft excel", n),
        AliasRecord(24, "word", c, _ctx(_OFFICE)),
        AliasRecord(24, "microsoft word", n),
        AliasRecord(25, "machine learning", n),
        AliasRecord(25, "ml", c, _ctx(frozenset(
            {"machine", "learning", "models", "ai", "data"}))),
        AliasRecord(26, "typescript", t),
        AliasRecord(27, "aws", t),
        AliasRecord(27, "amazon web services", n),
        AliasRecord(28, "git", t),
        AliasRecord(29, "linux", t),
        AliasRecord(30, "bash", c, _ctx(frozenset(
            {"shell", "scripting", "linux", "terminal", "script"}))),
        AliasRecord(31, "html", t),
        AliasRecord(32, "css", t),
        AliasRecord(33, "django", t),
        AliasRecord(34, "flask", t),
        AliasRecord(35, "pandas", t),
        AliasRecord(36, "data analysis", n),
        AliasRecord(36, "datenanalyse", t),
        AliasRecord(36, "data analyse", n),
        AliasRecord(37, "project management", n),
        AliasRecord(37, "projektmanagement", t),
        AliasRecord(37, "projectmanagement", t),
        AliasRecord(38, "communication", t),
        AliasRecord(38, "kommunikation", t),
        AliasRecord(38, "communicatie", t),
        AliasRecord(39, "slack", c, _ctx(frozenset(
            {"communication", "tools", "collaboration"}))),
        AliasRecord(40, "microsoft teams", n),
        AliasRecord(40, "teams", c, _ctx(_OFFICE | {"meetings", "microsoft"})),
    ]
    return records


@dataclass(frozen=True)
class NegatedMention:
    """One gold negated mention (skill + surface form)."""

    skill_id: int
    surface: str


@dataclass
class SyntheticPosting:
    posting_id: str
    title: str
    company: str
    source: str
    language: str
    cluster_id: str
    text: str
    gold_required: list[int] = field(default_factory=list)
    gold_preferred: list[int] = field(default_factory=list)
    gold_mentioned: list[int] = field(default_factory=list)
    negated_mentions: list[NegatedMention] = field(default_factory=list)
    failure_tags: list[str] = field(default_factory=list)
    ambiguity_tokens: list[str] = field(default_factory=list)

    @property
    def description_hash(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    def to_json(self) -> dict[str, object]:
        return {
            "posting_id": self.posting_id,
            "title": self.title,
            "company": self.company,
            "source": self.source,
            "language": self.language,
            "cluster_id": self.cluster_id,
            "description_hash": self.description_hash,
            "text": self.text,
            "gold_required": sorted(self.gold_required),
            "gold_preferred": sorted(self.gold_preferred),
            "gold_mentioned": sorted(self.gold_mentioned),
            "negated_mentions": [
                {"skill_id": m.skill_id, "surface": m.surface}
                for m in self.negated_mentions
            ],
            "failure_tags": sorted(self.failure_tags),
            "ambiguity_tokens": sorted(self.ambiguity_tokens),
        }


_SOURCES = ("board_a", "board_b", "board_c", "board_d")
_COMPANIES = tuple(f"Company {i:02d} {'BV' if i % 2 else 'GmbH'}" for i in range(1, 21))
_CITIES = ("Berlin", "Amsterdam", "Munich", "Utrecht", "Hamburg", "Eindhoven",
           "Cologne", "Rotterdam", "Stuttgart", "Groningen")
_TITLES = ("Backend Engineer", "Software Developer", "Data Analyst", "Platform Engineer",
           "Frontend Developer", "Systems Engineer", "Full Stack Developer",
           "DevOps Engineer", "QA Engineer", "Mobile Developer", "Cloud Architect",
           "Security Engineer")

_FILLER = (
    "You will partner with product managers on quarterly roadmaps.",
    "The team runs weekly demos and monthly retrospectives.",
    "We pair program and review each other's changes carefully.",
    "You will mentor junior colleagues and share knowledge in guilds.",
    "Our roadmap includes a migration to a new data platform.",
    "You will join an on-call rotation roughly once per quarter.",
    "We work in two-week sprints with clear acceptance criteria.",
    "You will present technical findings to stakeholders regularly.",
    "The department is growing and opening a second office soon.",
    "You will help shape hiring interviews for your discipline.",
    "We invest in conference visits and internal training days.",
    "You will document architecture decisions for the whole team.",
    "Our customers range from startups to large enterprises.",
    "You will analyse incidents and drive preventive improvements.",
    "The role reports to the engineering manager of the platform group.",
    "We value pragmatic solutions over theoretical perfection.",
)

# Surface forms the generator may use per skill (must match dictionary).
_SURFACES: dict[int, tuple[str, ...]] = {
    1: ("Python", "Python 3", "python"), 2: ("Java", "Java 17"),
    3: ("JavaScript", "JavaScript", "JS"), 4: ("Go", "Golang"),
    5: ("C programming", "C language", "C/C++"), 6: ("C++", "C++17"),
    7: ("C#", "C Sharp"), 8: (".NET", "dotnet", "ASP.NET"),
    9: ("R", "RStudio", "R programming"), 10: ("Rust",), 11: ("Swift",),
    12: ("Ruby",), 13: ("SQL",), 14: ("PostgreSQL", "Postgres"),
    15: ("Kubernetes", "k8s"), 16: ("Docker",), 17: ("React", "React.js"),
    18: ("Angular",), 19: ("Node.js", "Node"), 20: ("Spring Boot", "Spring"),
    21: ("Apache Spark", "Spark"), 22: ("Kafka",),
    23: ("Excel", "Microsoft Excel"), 24: ("Word", "Microsoft Word"),
    25: ("machine learning", "ML"),
    26: ("TypeScript",), 27: ("AWS", "Amazon Web Services"), 28: ("Git",),
    29: ("Linux",), 30: ("Bash",), 31: ("HTML",), 32: ("CSS",),
    33: ("Django",), 34: ("Flask",), 35: ("pandas",),
    36: ("data analysis", "Datenanalyse", "data-analyse"),
    37: ("project management", "Projektmanagement", "projectmanagement"),
    38: ("communication", "Kommunikation", "communicatie"),
    39: ("Slack",), 40: ("Microsoft Teams", "Teams"),
}
_PLAIN_SKILLS = (1, 2, 3, 6, 7, 8, 13, 14, 15, 16, 17, 19, 20, 25, 26,
                 27, 28, 29, 31, 32, 33, 34, 35)
_NEGATABLE = (1, 2, 3, 6, 13, 14, 15, 16, 17, 26, 27, 28, 29, 33)

_EN_REQ = (
    "Experience with {s} is required.",
    "Strong knowledge of {s}.",
    "Proficiency in {s}.",
    "Hands-on experience with {s} and modern tooling.",
    "You have worked with {s} in production systems.",
    "{s} experience required for this role.",
    "Solid {s} programming skills." ,
)
_EN_PREF = (
    "Experience with {s} is a plus.",
    "Nice to have: {s}.",
    "{s} knowledge would be an advantage.",
)
_EN_NEG = (
    "No experience with {s} required.",
    "{s} is not required for this role.",
    "You can apply without prior {s} experience.",
    "No {s} knowledge is needed.",
    "{s} is not a requirement here.",
)
_EN_ABOUT = (
    "We are a growing company. Our engineers love {a} and {b}. "
    "We use Slack and Microsoft Teams to collaborate every day.",
    "Founded in 2015, we build tools for modern teams. "
    "Our office dog Ruby greets visitors. We chat on Slack.",
    "We value openness and craft. The team experiments with {a} "
    "in hack weeks and shares results over Microsoft Teams.",
)
_EN_BENEFITS = (
    "Competitive salary, great benefits, and a fun working environment. "
    "You will start in spring with a structured onboarding.",
    "Excellent benefits including a pension plan. Send your CV in Word "
    "format or apply now through our portal.",
)
_EEO = (
    "We are an equal opportunity employer and welcome applications from "
    "all qualified candidates."
)


def _surface(rng: random.Random, skill: int) -> str:
    return rng.choice(_SURFACES[skill])


def _en_posting(
    rng: random.Random, pid: str, *, negation: bool = False,
    ambiguity: str | None = None, boilerplate: bool = True,
) -> SyntheticPosting:
    title = rng.choice(_TITLES)
    company = rng.choice(_COMPANIES)
    required = rng.sample(_PLAIN_SKILLS, rng.randint(2, 4))
    negated_skills = (
        rng.sample([s for s in _NEGATABLE if s not in required], rng.randint(1, 2))
        if negation else []
    )
    preferred = [
        s for s in rng.sample(_PLAIN_SKILLS, 3)
        if s not in required and s not in negated_skills
    ][:1]
    negated: list[NegatedMention] = []
    tags: list[str] = []
    amb_tokens: list[str] = []
    lines = [f"We are hiring a {title} to join our team in {rng.choice(_CITIES)}.", ""]
    lines += ["Responsibilities",
              f"You will build and maintain services with { _surface(rng, required[0])} "
              "and collaborate with product and design.",
              " ".join(rng.sample(_FILLER, rng.randint(2, 3))), ""]
    lines.append("Requirements")
    for skill in required:
        lines.append("- " + rng.choice(_EN_REQ).format(s=_surface(rng, skill)))
    if negation:
        tags.append("negation")
        for skill in negated_skills:
            lines.append("- " + rng.choice(_EN_NEG).format(s=_surface(rng, skill)))
            negated.append(NegatedMention(skill, SKILLS[skill]))
    if ambiguity:
        tags.append("ambiguity")
        amb_tokens.append(ambiguity)
        sentence, gold_skills = _ambiguity_sentence(rng, ambiguity)
        lines.append("- " + sentence)
        for gold in gold_skills:
            if gold not in required:
                required.append(gold)
    if preferred:
        lines += ["", "Nice to have"]
        for skill in preferred:
            lines.append("- " + rng.choice(_EN_PREF).format(s=_surface(rng, skill)))
    mentioned: list[int] = []
    if boilerplate:
        tags.append("boilerplate")
        a, b = rng.sample(_PLAIN_SKILLS, 2)
        about_template = rng.choice(_EN_ABOUT)
        about = about_template.format(a=_surface(rng, a), b=_surface(rng, b))
        mentioned = [39]
        if "Microsoft Teams" in about:
            mentioned.append(40)
        if "{a}" in about_template:
            mentioned.append(a)
        if "{b}" in about_template:
            mentioned.append(b)
        benefits = rng.choice(_EN_BENEFITS)
        if "Word" in benefits:
            mentioned.append(24)
        lines += ["", "About us", about, "", "Benefits", benefits, "", _EEO]
    text = "\n".join(lines)
    return SyntheticPosting(
        posting_id=pid, title=title, company=company,
        source=rng.choice(_SOURCES), language="en", cluster_id=f"cl-{pid}",
        text=text, gold_required=sorted(set(required)),
        gold_preferred=sorted(set(preferred)), gold_mentioned=sorted(set(mentioned)),
        negated_mentions=negated, failure_tags=tags, ambiguity_tokens=amb_tokens,
    )


def _ambiguity_sentence(rng: random.Random, amb: str) -> tuple[str, list[int]]:
    """One ambiguity-token sentence; returns (text, gold skill ids)."""
    skill_forms: dict[str, tuple[tuple[str, ...], list[int]]] = {
        "go": (("Experience with Go and microservices in backend systems.",
                "Strong Go programming skills for api development.",
                "Golang experience in production services."), [4]),
        "c": (("Solid C programming experience on embedded systems.",
               "C language knowledge for firmware development.",
               "Experience with C/C++ in systems software."), [5]),
        "r": (("R for statistical analysis and data modeling.",
               "RStudio and R programming for analytics work.",
               "Statistical modeling with R and ggplot."), [9]),
        "java": (("Java 17 experience with Spring Boot services.",
                  "Strong Java programming skills for backend apis."), [2, 20]),
    }
    trap_forms: dict[str, tuple[tuple[str, ...], list[int]]] = {
        "go": (("You go the extra mile for our customers every day.",
                "Go above and beyond for every client you support.",
                "You will go on site visits with the sales team."), []),
        "c": (("A grade C or above in mathematics is welcome.",
               "You will work in building C on our campus.",
               "Category C driving licence is a bonus."), []),
        "r": (("You will join our R&D team and support research projects.",
               "You report to the R&D manager in our lab.",
               "Section R of the handbook describes travel policy."), []),
        "java": (("JavaScript experience with React components.",
                  "Modern JavaScript and TypeScript frontend work."), [3, 17]),
    }
    watch_skill: dict[str, tuple[str, list[int]]] = {
        "rust": ("Rust programming for systems software.", [10]),
        "excel": ("Microsoft Excel for reporting and spreadsheets.", [23]),
        "spring": ("Spring framework experience with Java services.", [20, 2]),
        "swift": ("Swift development for iOS mobile apps.", [11]),
        "ruby": ("Ruby on Rails web development experience.", [12]),
    }
    watch_trap: dict[str, str] = {
        "rust": "You will inspect rust-proof equipment on site.",
        "excel": "You excel at teamwork and clear writing.",
        "spring": "The role starts in spring after onboarding.",
        "swift": "You ensure swift response times for support tickets.",
        "ruby": "You will plan our ruby anniversary celebration.",
    }
    if amb in skill_forms:
        if rng.random() < 0.5:
            forms, _gold = skill_forms[amb]
            chosen = rng.choice(forms)
            gold = {"go": [4], "c": [5], "r": [9], "java": [2]}[amb]
            if "Spring Boot" in chosen:
                gold = [2, 20]
            if "C/C++" in chosen:
                gold = [5, 6]
            return chosen, gold
        forms, gold = trap_forms[amb]
        chosen = rng.choice(forms)
        if amb == "java":
            gold = [3, 26] if "TypeScript" in chosen else [3, 17]
        return chosen, gold
    if rng.random() < 0.5:
        return watch_skill[amb]
    return watch_trap[amb], []


_DE_REQ = (
    "Erfahrung mit {s} ist erforderlich.",
    "Gute Kenntnisse in {s}.",
    "Sie haben Erfahrung mit {s} in produktiven Systemen.",
)
_DE_NEG = (
    "Keine Erfahrung mit {s} erforderlich.",
    "{s} ist nicht erforderlich.",
    "Sie können sich ohne {s}-Erfahrung bewerben.",
)
_DE_SURFACES = {36: "Datenanalyse", 37: "Projektmanagement", 38: "Kommunikation"}


def _de_posting(rng: random.Random, pid: str) -> SyntheticPosting:
    required = rng.sample(_PLAIN_SKILLS, 3)
    local = rng.choice((36, 37, 38))
    negated: list[NegatedMention] = []
    lines = [f"Wir suchen einen {rng.choice(_TITLES)} für unser Team in {rng.choice(_CITIES)}.", "",
             "Aufgaben", f"Sie entwickeln Dienste mit {_surface(rng, required[0])} "
             "und arbeiten mit Produktteams zusammen.", "", "Anforderungen"]
    for skill in required:
        lines.append("- " + rng.choice(_DE_REQ).format(s=_surface(rng, skill)))
    lines.append("- " + rng.choice(_DE_REQ).format(s=_DE_SURFACES[local]))
    required.append(local)
    tags = ["multilingual"]
    if rng.random() < 0.5:
        skill = rng.choice([s for s in _NEGATABLE if s not in required])
        lines.append("- " + rng.choice(_DE_NEG).format(s=_surface(rng, skill)))
        negated.append(NegatedMention(skill, SKILLS[skill]))
        tags.append("negation")
    preferred: list[int] = []
    if rng.random() < 0.5:
        skill = rng.choice([s for s in _PLAIN_SKILLS if s not in required])
        lines += ["", "Wünschenswert", f"- {_surface(rng, skill)} ist wünschenswert."]
        preferred.append(skill)
    lines += ["", "Über uns",
              "Wir sind ein wachsendes Unternehmen und nutzen Slack im Alltag. "
              "Unsere Teams schätzen offene Kommunikation.",
              "", "Wir bieten", "Ein modernes Büro und flexible Arbeitszeiten."]
    return SyntheticPosting(
        posting_id=pid, title=rng.choice(_TITLES), company=rng.choice(_COMPANIES),
        source=rng.choice(_SOURCES), language="de", cluster_id=f"cl-{pid}",
        text="\n".join(lines), gold_required=sorted(set(required)),
        gold_preferred=preferred, gold_mentioned=[39, 38],
        negated_mentions=negated, failure_tags=[*tags, "boilerplate"],
    )


_NL_REQ = (
    "Ervaring met {s} is vereist.",
    "Goede kennis van {s}.",
    "Je hebt ervaring met {s} in productie.",
)
_NL_NEG = (
    "Geen ervaring met {s} vereist.",
    "{s} is niet vereist.",
    "Je kunt solliciteren zonder {s}-ervaring.",
)
_NL_SURFACES = {36: "data-analyse", 37: "projectmanagement", 38: "communicatie"}


def _nl_posting(rng: random.Random, pid: str) -> SyntheticPosting:
    required = rng.sample(_PLAIN_SKILLS, 3)
    local = rng.choice((36, 37, 38))
    negated: list[NegatedMention] = []
    lines = [f"Wij zoeken een {rng.choice(_TITLES)} voor ons team in {rng.choice(_CITIES)}.", "",
             "Werkzaamheden", f"Je bouwt diensten met {_surface(rng, required[0])} "
             "en werkt samen met productteams.", "", "Vereisten"]
    for skill in required:
        lines.append("- " + rng.choice(_NL_REQ).format(s=_surface(rng, skill)))
    lines.append("- " + rng.choice(_NL_REQ).format(s=_NL_SURFACES[local]))
    required.append(local)
    tags = ["multilingual"]
    if rng.random() < 0.5:
        skill = rng.choice([s for s in _NEGATABLE if s not in required])
        lines.append("- " + rng.choice(_NL_NEG).format(s=_surface(rng, skill)))
        negated.append(NegatedMention(skill, SKILLS[skill]))
        tags.append("negation")
    preferred: list[int] = []
    if rng.random() < 0.5:
        skill = rng.choice([s for s in _PLAIN_SKILLS if s not in required])
        lines += ["", "Pré", f"- {_surface(rng, skill)} is een pluspunt."]
        preferred.append(skill)
    lines += ["", "Over ons",
              "Wij zijn een groeiend bedrijf en gebruiken Slack elke dag. "
              "Onze teams waarderen open communicatie.",
              "", "Wij bieden", "Een modern kantoor en flexibele werktijden."]
    return SyntheticPosting(
        posting_id=pid, title=rng.choice(_TITLES), company=rng.choice(_COMPANIES),
        source=rng.choice(_SOURCES), language="nl", cluster_id=f"cl-{pid}",
        text="\n".join(lines), gold_required=sorted(set(required)),
        gold_preferred=preferred, gold_mentioned=[39, 38],
        negated_mentions=negated, failure_tags=[*tags, "boilerplate"],
    )


def generate(seed: int = GENERATOR_SEED) -> list[SyntheticPosting]:
    """Generate the full synthetic set deterministically from *seed*."""
    rng = random.Random(seed)  # noqa: S311 (deterministic synthetic data)
    postings: list[SyntheticPosting] = []
    counter = 0

    def next_id() -> str:
        nonlocal counter
        counter += 1
        return f"syn-{counter:04d}"

    for _ in range(140):
        postings.append(_en_posting(rng, next_id(), negation=rng.random() < 0.25))
    for _ in range(70):
        postings.append(_en_posting(rng, next_id(), negation=True))
    for token in ("go", "c", "r", "java"):
        for _ in range(200):
            postings.append(_en_posting(rng, next_id(), ambiguity=token))
    for token in ("rust", "excel", "spring", "swift", "ruby"):
        for _ in range(24):
            postings.append(_en_posting(rng, next_id(), ambiguity=token))
    for _ in range(60):
        postings.append(_de_posting(rng, next_id()))
    for _ in range(60):
        postings.append(_nl_posting(rng, next_id()))
    # Near-duplicate groups: base + 2 light variants sharing a cluster.
    for group in range(15):
        base = _en_posting(rng, next_id())
        base.cluster_id = f"cl-neardup-{group:02d}"
        postings.append(base)
        for variant in range(2):
            clone = SyntheticPosting(
                posting_id=next_id(), title=base.title, company=base.company,
                source=rng.choice(_SOURCES), language="en",
                cluster_id=base.cluster_id,
                text=base.text.replace(
                    "join our team in", f"join our {rng.choice(_CITIES)} team in", 1
                ) + f"\nReference code ND{group}-{variant}.",
                gold_required=list(base.gold_required),
                gold_preferred=list(base.gold_preferred),
                gold_mentioned=list(base.gold_mentioned),
                negated_mentions=list(base.negated_mentions),
                failure_tags=list(base.failure_tags),
                ambiguity_tokens=list(base.ambiguity_tokens),
            )
            postings.append(clone)
    return postings
