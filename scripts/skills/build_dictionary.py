#!/usr/bin/env python3
"""Build skill dictionary v1 from pinned upstream artefacts (Gate 2 T1).

Reads data/skill_dictionary/upstream/ (see download_upstream.py), applies
segregation classification, wave-1 curation (CURATION_PLAN.md), alias
generation with ambiguity dispositions, immutable ID allocation and the
Q1-Q6 build gates (SCHEMA_DRAFT.md section 7). Writes artefacts under
data/skill_dictionary/build/ and handoffs under .../handoffs/.

Frequency basis (honest label): no permitted real calibration captures
exist yet (M23: 0 classes permitted), so wave-1 frequency uses
dictionary-internal signals (O*NET occupation-linkage counts, ESCO
alt-label/indegree counts) through a seeded synthetic corpus. Synthetic
frequencies are never presented as real-corpus evidence.

Stdlib only. No database access. Deterministic and hash-seed
independent: every set-derived sequence is sorted (or deduplicated in
draw order) before sampling, thresholding or ID allocation, so output
bytes do not depend on PYTHONHASHSEED. Pinning PYTHONHASHSEED=0 is
belt-and-braces only. Canonical v1 is the preserved artefact
(data/skill_dictionary/preserved/dictionary_v1.json.gz.b64 ->
dictionary_v1.json SHA-256 3b9f3598...); builds from the fixed code
produce a v2 candidate, never a reproduced v1.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from jobindex.skills.dictionary.normalize import (  # noqa: E402
    NORMALIZATION_VERSION,
    normalize_surface,
)

DATA = ROOT / "data" / "skill_dictionary"
UPSTREAM = DATA / "upstream"
BUILD = DATA / "build"
HANDOFFS = DATA / "handoffs"
CURATION = DATA / "curation"
DICT_VERSION = 1
SEED = 20261208
SYNTHETIC_POSTINGS = 3000
CROSS_DOMAIN_DF_THRESHOLD = 5
# Wave-1 scope re-confirmation (CURATION_PLAN.md section 2.1): realized
# O*NET distinct technologies (8,753 measured) exceed the 1,500-4,000
# planning envelope, so wave 1 takes technologies linked to >=2
# occupations or flagged hot/in-demand; singletons defer to wave 2.
ONET_MIN_OCCUPATIONS = 2

TRANSVERSAL_SCHEME = "http://data.europa.eu/esco/concept-scheme/skill-transversal-groups"
TRANSVERSAL_REUSE = "http://data.europa.eu/esco/skill-reuse-level/transversal"

# Curated abbreviation pairs (CURATION_PLAN.md section 3.1 item 3).
ABBREVIATIONS: dict[str, list[tuple[str, str]]] = {
    "javascript": [("js", "context_required")],
    "typescript": [("ts", "context_required")],
    "kubernetes": [("k8s", "token")],
    "postgresql": [("postgres", "token")],
    "google cloud platform": [("gcp", "token")],
    "microsoft azure": [("azure", "context_required")],
    "amazon web services": [("aws", "token")],
    "machine learning": [("ml", "context_required")],
    "artificial intelligence": [("ai", "context_required")],
    "application programming interface": [("api", "token"), ("apis", "token")],
    "structured query language": [("sql", "token")],
    "continuous integration": [("ci", "context_required")],
    "continuous delivery": [("cd", "context_required")],
}

# Version-suffixed forms admitted per family (section 3.1 item 4).
VERSION_FORMS: dict[str, list[str]] = {
    "python": ["python 3", "python3"],
    "java": ["java 8", "java 11", "java 17", "java 21"],
    "c++": ["c++11", "c++14", "c++17", "c++20", "cpp"],
    "c#": ["c sharp", "csharp"],
    ".net": ["dotnet", "dot net", ".net core", "asp.net"],
    "sql server": ["sql server 2019", "sql server 2022", "mssql"],
    "node.js": ["nodejs", "node js"],
    "react": ["react.js", "reactjs"],
}

# Watchlist dispositions (CURATION_PLAN.md section 3.2). Keys are normalized
# canonical labels; values override the canonical alias match mode.
WATCHLIST_CONTEXT: dict[str, str] = {
    "rust": "tech-neighbour",
    "swift": "tech-neighbour",
    "dart": "tech-neighbour",
    "ruby": "tech-neighbour",
    "python": "tech-neighbour",
    "excel": "product-context",
    "microsoft excel": "product-context",
    "word": "product-context",
    "microsoft word": "product-context",
    "access": "product-context",
    "microsoft access": "product-context",
    "outlook": "product-context",
    "microsoft outlook": "product-context",
    "teams": "product-context",
    "microsoft teams": "product-context",
    "slack": "product-context",
    "notion": "product-context",
    "spring": "tech-neighbour",
    "spark": "tech-neighbour",
    "apache spark": "tech-neighbour",
    "kafka": "tech-neighbour",
    "apache kafka": "tech-neighbour",
    "angular": "tech-neighbour",
    "react": "tech-neighbour",
    "node": "tech-neighbour",
    "node.js": "tech-neighbour",
    "shell": "tech-neighbour",
    "bash": "tech-neighbour",
}

# Qualified token-mode forms for watchlist skills (section 3.2).
QUALIFIED_FORMS: dict[str, list[str]] = {
    "rust": ["rust programming", "rust language"],
    "swift": ["swift programming", "swift language"],
    "dart": ["dart programming", "dart language"],
    "ruby": ["ruby programming", "ruby on rails"],
    "python": ["python programming", "python language"],
    "spring": ["spring boot", "spring framework"],
    "spark": ["apache spark", "pyspark"],
    "kafka": ["apache kafka"],
    "angular": ["angularjs", "angular framework"],
    "react": ["react.js", "reactjs"],
    "node": ["node.js", "nodejs"],
    "excel": ["microsoft excel", "ms excel"],
    "word": ["microsoft word", "ms word"],
    "access": ["microsoft access", "ms access"],
    "outlook": ["microsoft outlook"],
    "teams": ["microsoft teams", "ms teams"],
}

STOPLIST: dict[str, str] = {
    "go": "lowercase 'go' is a verb/noun, never the language (section 3.2); 'Go' is "
    "exact_case_sensitive",
    "c": "single letter; use 'c programming' / 'c language' / 'C/C++'",
    "r": "single letter; use 'r programming' / 'rstudio'; 'R' is exact_case_sensitive",
    "it": "initialism collision (pronoun); spelled-out forms only",
    "us": "initialism collision (pronoun/country); spelled-out forms only",
    "pm": "initialism collision (time/role); spelled-out forms only",
    "hr": "initialism collision in non-HR senses; spelled-out forms only",
}

CONTEXT_RULES: dict[str, dict] = {
    "tech-neighbour": {
        "description": "Emit only with a technology neighbour token in the same segment, or "
        "co-occurrence with an unambiguous technology skill in the same segment.",
        "neighbour_tokens": [
            "programming",
            "developer",
            "software",
            "code",
            "coding",
            "framework",
            "library",
            "backend",
            "frontend",
            "api",
            "engineer",
            "development",
            "script",
            "runtime",
            "compiler",
            "sdk",
        ],
        "window_tokens": 12,
    },
    "product-context": {
        "description": "Emit only with an office/product neighbour token in the same segment, "
        "or original-text capitalisation matching the product name.",
        "neighbour_tokens": [
            "microsoft",
            "office",
            "spreadsheet",
            "document",
            "email",
            "calendar",
            "workspace",
            "365",
            "suite",
            "application",
            "software",
        ],
        "window_tokens": 12,
    },
    "go-language": {
        "description": "Original-text token exactly 'Go' plus a programming neighbour in the "
        "same segment.",
        "neighbour_tokens": [
            "golang",
            "goroutine",
            "programming",
            "developer",
            "backend",
            "microservices",
            "concurrency",
        ],
        "window_tokens": 12,
    },
    "r-language": {
        "description": "Original-text token exactly 'R' plus a statistics/data neighbour in the "
        "same segment.",
        "neighbour_tokens": [
            "statistics",
            "statistical",
            "rstudio",
            "data",
            "analysis",
            "programming",
            "modelling",
            "modeling",
        ],
        "window_tokens": 12,
    },
    "js-abbrev": {
        "description": "Abbreviation 'js' emits JavaScript only with a technology neighbour in "
        "the same segment.",
        "neighbour_tokens": [
            "javascript",
            "frontend",
            "web",
            "node",
            "react",
            "typescript",
            "developer",
        ],
        "window_tokens": 12,
    },
    "ambiguous-form": {
        "description": "Form maps to multiple skills; emit only the skill(s) with an "
        "unambiguous co-occurring technology skill in the same segment.",
        "neighbour_tokens": [],
        "window_tokens": 12,
    },
}

BOILERPLATE_PHRASES: list[dict] = [
    {"phrase": phrase, "category": category}
    for category, phrases in {
        "equal_opportunity": [
            "equal opportunity employer",
            "equal employment opportunity",
            "we are an equal opportunity",
            "without regard to race",
            "affirmative action",
            "reasonable accommodation",
        ],
        "benefits_legal": [
            "benefits include",
            "competitive salary",
            "health insurance",
            "401(k)",
            "paid time off",
            "dental insurance",
            "vision insurance",
            "retirement plan",
            "stock options",
        ],
        "company_boilerplate": [
            "about us",
            "about the company",
            "our company",
            "who we are",
            "our mission",
            "join our team",
            "fast-paced environment",
            "dynamic team",
            "great place to work",
        ],
        "process_boilerplate": [
            "apply now",
            "how to apply",
            "job description",
            "responsibilities include",
            "duties include",
            "the ideal candidate",
            "we are looking for",
            "position summary",
            "job summary",
        ],
    }.items()
    for phrase in phrases
]

NEGATION_CUES: list[str] = [
    "no experience with",
    "no experience in",
    "no prior experience",
    "not required",
    "not a requirement",
    "no requirement",
    "without",
    "not needed",
    "not necessary",
    "no knowledge of",
    "not expected",
    "not mandatory",
    "no background in",
    "isn't required",
    "is not required",
    "not essential",
    "no formal",
    "no specific",
    "does not require",
    "do not require",
    "no need for",
    "not a must",
    "not required to have",
]

# JobIndex-coined cross-domain skills (CURATION_PLAN.md section 2.3 option b).
# Original wording in common workplace vocabulary; no ESCO transversal label
# text, definitions or hierarchy structure copied.
COINED: list[tuple[str, str]] = [
    (
        "clear written communication",
        "Generic workplace writing skill; coined to cover the transversal gap.",
    ),
    ("verbal communication", "Generic spoken-communication skill; coined wording."),
    ("team collaboration", "Generic teamwork skill; coined wording."),
    ("problem solving", "Generic analytical skill; coined wording."),
    ("time management", "Generic self-organisation skill; coined wording."),
    ("attention to detail", "Generic accuracy skill; coined wording."),
    ("adaptability", "Generic flexibility skill; coined wording."),
    ("critical thinking", "Generic reasoning skill; coined wording."),
    ("leadership", "Generic people-leadership skill; coined wording."),
    ("mentoring", "Generic coaching skill; coined wording."),
    ("stakeholder communication", "Generic stakeholder skill; coined wording."),
    ("cross-functional collaboration", "Generic cross-team skill; coined wording."),
    ("prioritisation", "Generic prioritisation skill; coined wording (UK spelling canonical)."),
    ("decision making", "Generic judgement skill; coined wording."),
    ("conflict resolution", "Generic workplace skill; coined wording."),
    ("customer focus", "Generic service-orientation skill; coined wording."),
    ("analytical thinking", "Generic analysis skill; coined wording."),
    ("creativity", "Generic creative skill; coined wording."),
    ("self organisation", "Generic self-management skill; coined wording."),
    ("presentation skills", "Generic presenting skill; coined wording."),
]

ISCO_SCREEN = re.compile(
    r"\b(professionals|technicians|associate professionals|plant and machine operators)\b$"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_esco() -> tuple[list[dict], dict[str, dict]]:
    skills: list[dict] = []
    with gzip.open(
        UPSTREAM / "esco" / "esco_skills_v1.2.1.jsonl.gz", "rt", encoding="utf-8"
    ) as handle:
        for line in handle:
            if line.strip():
                skills.append(json.loads(line))
    concepts: dict[str, dict] = {}
    with gzip.open(
        UPSTREAM / "esco" / "esco_concepts_v1.2.1.jsonl.gz", "rt", encoding="utf-8"
    ) as handle:
        for line in handle:
            if line.strip():
                item = json.loads(line)
                concepts[item["uri"]] = item
    return skills, concepts


def load_onet() -> dict[str, dict]:
    raw = (UPSTREAM / "onet" / "Software Skills.txt").read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(raw), delimiter="\t")
    techs: dict[str, dict] = {}
    for row in reader:
        # O*NET 31.0 columns: "Workplace Example" is the technology name,
        # "Element Name" is its commodity/category.
        example = (row.get("Workplace Example") or row.get("Example") or "").strip()
        if not example:
            continue
        key = normalize_surface(example)
        entry = techs.setdefault(
            key,
            {
                "name": example,
                "occupations": set(),
                "commodities": set(),
                "hot": False,
                "in_demand": False,
            },
        )
        entry["occupations"].add(row.get("O*NET-SOC Code", ""))
        entry["commodities"].add(
            (row.get("Element Name") or row.get("Commodity Title") or "").strip()
        )
        entry["hot"] = entry["hot"] or (row.get("Hot Technology") or "").strip().upper() == "Y"
        entry["in_demand"] = (
            entry["in_demand"] or (row.get("In Demand") or "").strip().upper() == "Y"
        )
    return techs


def concept_chain(uri: str, concepts: dict[str, dict]) -> list[str]:
    chain: list[str] = []
    seen: set[str] = set()
    current: str | None = uri
    while current and current not in seen:
        seen.add(current)
        chain.append(current)
        links = concepts.get(current, {}).get("_links", {})
        broader = links.get("broaderConcept", [])
        current = broader[0]["uri"] if broader else None
    return chain


def transversal_concept_set(concepts: dict[str, dict]) -> set[str]:
    flagged: set[str] = set()
    for uri, concept in concepts.items():
        schemes = {item["uri"] for item in concept.get("_links", {}).get("isInScheme", [])}
        if TRANSVERSAL_SCHEME in schemes:
            flagged.add(uri)
    return flagged


def classify_esco(skills: list[dict], concepts: dict[str, dict]) -> dict[str, dict]:
    trans_concepts = transversal_concept_set(concepts)
    info: dict[str, dict] = {}
    for skill in skills:
        links = skill.get("_links", {})
        schemes = {item["uri"] for item in links.get("isInScheme", [])}
        reuse = {item["uri"] for item in links.get("hasReuseLevel", [])}
        broader_skills = [item["uri"] for item in links.get("broaderSkill", [])]
        hierarchy = [item["uri"] for item in links.get("broaderHierarchyConcept", [])]
        flag = "none"
        if skill.get("harvest_defect"):
            # Classification evidence unavailable upstream; fail closed.
            flag = "other_share_alike"
        elif TRANSVERSAL_SCHEME in schemes or TRANSVERSAL_REUSE in reuse:
            flag = "transversal_cc_by_sa"
        elif any(uri in trans_concepts for uri in hierarchy):
            flag = "transversal_cc_by_sa"
        label_en = skill.get("preferredLabel", {}).get("en") or skill.get("title", "")
        if flag == "none" and ISCO_SCREEN.search(normalize_surface(label_en)):
            flag = "isco08_derived"
        chain_titles: list[str] = []
        for uri in hierarchy:
            for step in concept_chain(uri, concepts):
                title = concepts.get(step, {}).get("title", step)
                if title not in chain_titles:
                    chain_titles.append(title)
        info[skill["uri"]] = {
            "uri": skill["uri"],
            "label": label_en,
            "alt_labels": sorted(
                set(skill.get("alternativeLabel", {}).get("en", []))
                | set(skill.get("alternativeLabel", {}).get("en-us", []))
            ),
            "flag": flag,
            "broader_skills": broader_skills,
            "hierarchy": hierarchy,
            "hierarchy_path": " > ".join(chain_titles),
            "schemes": sorted(schemes),
        }
    # Classification follows CURATION_PLAN.md section 5 item 2: the
    # broader-concept (hierarchy) path reaches the transversal hierarchy,
    # evidenced by scheme membership, transversal reuse level, or a
    # broaderHierarchyConcept chain intersecting the transversal concept
    # set. Skill-to-skill broaderSkill ancestry alone does not flag: most
    # occupation-specific skills sit under generic transversal parents
    # without belonging to the transversal hierarchy.
    return info


def ict_branch_uris(concepts: dict[str, dict]) -> set[str]:
    branches: set[str] = set()
    for uri in concepts:
        if "/isced-f/06" in uri:
            branches.add(uri)
    for uri, concept in concepts.items():
        title = (concept.get("title") or "").lower()
        code = concept.get("code") or ""
        if code.startswith("S") and (
            "computer" in title or "information and communication" in title
        ):
            branches.add(uri)
    return branches


def is_ict(item: dict, branches: set[str], concepts: dict[str, dict]) -> bool:
    for uri in item["hierarchy"]:
        if uri in branches:
            return True
        if any(step in branches for step in concept_chain(uri, concepts)):
            return True
    return False


def synthetic_frequencies(weights: dict[str, float]) -> Counter:
    rng = random.Random(SEED)  # noqa: S311 - seeded synthetic corpus, not cryptographic
    keys = sorted(weights)
    population_weights = [weights[key] for key in keys]
    # Fixed pseudo-hash order (SHA-256 of seed+key): the deterministic
    # analogue of the original set-iteration subset selection. Process
    # hash order must never feed sampling (it varies with
    # PYTHONHASHSEED); a per-posting shuffle would change the df
    # distribution and the wave-1 inclusion set materially.
    order = {
        key: hashlib.sha256(f"{SEED}:{key}".encode()).digest() for key in keys
    }
    df: Counter = Counter()
    for _ in range(SYNTHETIC_POSTINGS):
        size = rng.randint(8, 20)
        unique = set(rng.choices(keys, weights=population_weights, k=size * 2))
        for key in sorted(unique, key=order.__getitem__)[:size]:
            df[key] += 1
    return df


def order_concept_keys(concept_keys: dict[str, dict]) -> list[str]:
    """Total order for ID allocation: source group, normalized label,
    then concept key as final tiebreaker (hash-seed independent)."""
    return sorted(
        concept_keys,
        key=lambda k: (
            0 if k.startswith("onet:") else 1 if k.startswith("esco:") else 2,
            normalize_surface(concept_keys[k]["label"]),
            k,
        ),
    )


def allocate_ids(
    concept_keys: dict[str, dict], registry: dict[str, dict], dict_version: int
) -> dict[str, int]:
    """Append-only allocation: existing IDs are never remapped; new
    keys take max+1 in order_concept_keys order."""
    next_id = max((row["skill_id"] for row in registry.values()), default=0) + 1
    for key in order_concept_keys(concept_keys):
        if key not in registry:
            registry[key] = {
                "skill_id": next_id,
                "concept_key": key,
                "allocated_in": dict_version,
                "allocation_basis": f"dictionary build v{dict_version}; append-only, "
                "never reused",
            }
            next_id += 1
    return {key: row["skill_id"] for key, row in registry.items() if key in concept_keys}


def default_match_mode(normalized: str) -> str:
    return "ngram" if " " in normalized else "token"


def generate_aliases(skill_key: str, label: str, extra_forms: list[tuple[str, str]]) -> list[dict]:
    """extra_forms: (surface, alias_type) upstream forms."""
    aliases: list[dict] = []
    seen: set[str] = set()

    def add(
        surface: str, alias_type: str, mode: str | None = None, rule: str | None = None
    ) -> None:
        normalized = normalize_surface(surface)
        if not normalized or normalized in seen:
            return
        seen.add(normalized)
        aliases.append(
            {
                "surface_form": surface,
                "surface_form_normalized": normalized,
                "alias_type": alias_type,
                "match_mode": mode or default_match_mode(normalized),
                "context_rule_ref": rule,
            }
        )

    label_norm = normalize_surface(label)
    # Base form strips upstream disambiguation suffixes so watchlist,
    # abbreviation and version rules key on the skill name itself
    # (ESCO "Java (computer programming)", O*NET "Java software").
    base = label_norm
    for suffix in (" computer programming", " programming language", " software"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    label_norm = base
    watch_rule = WATCHLIST_CONTEXT.get(label_norm)
    if label_norm == "go":
        add("Go", "canonical_label", "exact_case_sensitive", "go-language")
        add("golang", "synonym", "token")
    elif label_norm == "c":
        add("c programming", "synonym", "ngram")
        add("c language", "synonym", "ngram")
        add("C/C++", "synonym", "token")
    elif label_norm == "r":
        add("R", "canonical_label", "exact_case_sensitive", "r-language")
        add("r programming", "synonym", "ngram")
        add("rstudio", "synonym", "token")
        add("r studio", "synonym", "ngram")
    elif watch_rule:
        add(label, "canonical_label", "context_required", watch_rule)
        add(base, "synonym", "context_required", watch_rule)
    else:
        add(label, "canonical_label")
        if base != normalize_surface(label):
            add(base, "synonym")
    for surface, alias_type in extra_forms:
        add(surface, alias_type)
    for qualified in QUALIFIED_FORMS.get(label_norm, []):
        add(qualified, "synonym", default_match_mode(normalize_surface(qualified)))
    for surface, mode in ABBREVIATIONS.get(label_norm, []):
        rule = (
            "js-abbrev"
            if surface == "js"
            else ("ambiguous-form" if mode == "context_required" else None)
        )
        add(surface, "abbreviation", mode, rule)
    for surface in VERSION_FORMS.get(label_norm, []):
        add(surface, "spelling_variant")
    if label_norm == "javascript":
        add("java script", "spelling_variant", "ngram")
    if "-" in label:
        add(label.replace("-", " "), "punctuation_variant")
    if label_norm.endswith("ization"):
        add(label_norm[: -len("ization")] + "isation", "spelling_variant")
    if label_norm.endswith("isation"):
        add(label_norm[: -len("isation")] + "ization", "spelling_variant")
    return aliases


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dict-version",
        type=int,
        default=DICT_VERSION,
        help="dictionary version to build (default 1; use 2 for the v2 candidate)",
    )
    dict_version = parser.parse_args(argv).dict_version
    started = time.monotonic()
    decisions_path = CURATION / "pilot_decisions.json"
    decisions = (
        json.loads(decisions_path.read_text(encoding="utf-8")) if decisions_path.is_file() else {}
    )
    excluded_onet = set(decisions.get("excluded_onet_normalized", []))
    pilot_reviewed = set(decisions.get("pilot_reviewed_concept_keys", []))

    esco_skills, concepts = load_esco()
    onet_all = load_onet()
    onet = {
        key: tech
        for key, tech in onet_all.items()
        if len(tech["occupations"]) >= ONET_MIN_OCCUPATIONS or tech["hot"] or tech["in_demand"]
    }
    deferred_onet = sorted(set(onet_all) - set(onet))
    print(f"ESCO skills loaded: {len(esco_skills)}; concepts: {len(concepts)}")
    print(
        f"O*NET distinct technologies: {len(onet_all)}; wave-1: {len(onet)}; deferred: "
        "{len(deferred_onet)}"
    )

    esco_info = classify_esco(esco_skills, concepts)
    flagged = {uri: item for uri, item in esco_info.items() if item["flag"] != "none"}
    transversal_count = sum(
        1 for item in flagged.values() if item["flag"] == "transversal_cc_by_sa"
    )
    isco_count = sum(1 for item in flagged.values() if item["flag"] == "isco08_derived")
    print(f"segregation flagged: transversal={transversal_count} isco={isco_count}")

    branches = ict_branch_uris(concepts)
    candidates = {uri: item for uri, item in esco_info.items() if item["flag"] == "none"}
    ict_uris = {uri for uri, item in candidates.items() if is_ict(item, branches, concepts)}
    print(f"ESCO candidates: {len(candidates)}; ICT branch: {len(ict_uris)}")

    # Cross-source merge candidates: unique normalized label match.
    label_index: dict[str, list[str]] = defaultdict(list)
    for uri, item in candidates.items():
        label_index[normalize_surface(item["label"])].append(uri)
        for alt in item["alt_labels"]:
            label_index[normalize_surface(alt)].append(uri)
    merges: dict[str, str] = {}  # onet key -> esco uri
    ambiguous_merges: list[str] = []
    for key in sorted(onet):
        if key in excluded_onet:
            continue
        matches = sorted(set(label_index.get(key, [])))
        if len(matches) == 1:
            merges[key] = matches[0]
        elif len(matches) > 1:
            ambiguous_merges.append(key)
    merged_esco = set(merges.values())
    print(f"cross-source merges: {len(merges)}; ambiguous (not merged): {len(ambiguous_merges)}")

    # Synthetic frequencies (dictionary-internal weights, seeded).
    indegree: Counter = Counter()
    for item in candidates.values():
        for uri in item["broader_skills"]:
            indegree[uri] += 1
    # Log-scaled dictionary-internal weights so neither source dominates
    # the synthetic corpus by raw count magnitude alone.
    import math

    weights: dict[str, float] = {}
    for key, tech in onet.items():
        if key not in excluded_onet:
            weights[f"onet:{key}"] = 1.0 + math.log1p(len(tech["occupations"]))
    for uri, item in candidates.items():
        weights[f"esco:{uri}"] = 1.0 + math.log1p(len(item["alt_labels"]) + indegree.get(uri, 0))
    df = synthetic_frequencies(weights)

    included_esco: set[str] = set()
    for uri in candidates:
        freq = df.get(f"esco:{uri}", 0)
        if uri in merged_esco:
            included_esco.add(uri)
        elif uri in ict_uris:
            # ICT branch membership is the wave-1 technology-scope
            # criterion; synthetic df at this corpus size is too noisy
            # to gate core ICT skills (e.g. Java) in or out.
            included_esco.add(uri)
        elif freq >= CROSS_DOMAIN_DF_THRESHOLD:
            included_esco.add(uri)
    print(f"ESCO wave-1 included: {len(included_esco)}")

    # Skill assembly.
    skills_out: list[dict] = []
    mappings: list[dict] = []
    concept_keys: dict[str, dict] = {}

    def add_skill(concept_key: str, label: str, domain: str, source_class: str) -> None:
        concept_keys[concept_key] = {
            "label": label,
            "domain": domain,
            "source_class": source_class,
        }

    for key in sorted(onet):
        if key in excluded_onet:
            continue
        tech = onet[key]
        add_skill(f"onet:{key}", tech["name"], "technology", "onet_cc_by_4_0")
        mappings.append(
            {
                "source": "onet",
                "source_version": "31.0",
                "upstream_concept_id": f"onet-technology:{key}",
                "upstream_label": tech["name"],
                "upstream_hierarchy_path": "; ".join(sorted(tech["commodities"])),
                "concept_key": f"onet:{key}",
                "include_in_seed": True,
                "modification_type": "verbatim_label",
                "licence": "CC-BY-4.0",
                "source_class": "onet_cc_by_4_0",
                "segregation_flag": "none",
                "curation_status": "accepted",
                "decision_note": f"Distinct technology; {len(tech['occupations'])} occupation "
                "linkages in O*NET 31.0 Software Skills.",
            }
        )
    for key, uri in sorted(merges.items()):
        item = candidates[uri]
        concept_keys[f"onet:{key}"]["source_class"] = "cc_by_4_0+onet_cc_by_4_0"
        mappings.append(
            {
                "source": "esco",
                "source_version": "1.2.1",
                "upstream_concept_id": uri,
                "upstream_label": item["label"],
                "upstream_hierarchy_path": item["hierarchy_path"],
                "concept_key": f"onet:{key}",
                "include_in_seed": True,
                "modification_type": "merged",
                "licence": "CC-BY-4.0",
                "source_class": "cc_by_4_0",
                "segregation_flag": "none",
                "curation_status": "accepted",
                "decision_note": "Cross-source merge: unique normalized label match with O*NET "
                "technology.",
            }
        )
    for uri in sorted(included_esco - merged_esco):
        item = candidates[uri]
        domain = "technology" if uri in ict_uris else "cross_domain"
        add_skill(f"esco:{uri}", item["label"], domain, "cc_by_4_0")
        mappings.append(
            {
                "source": "esco",
                "source_version": "1.2.1",
                "upstream_concept_id": uri,
                "upstream_label": item["label"],
                "upstream_hierarchy_path": item["hierarchy_path"],
                "concept_key": f"esco:{uri}",
                "include_in_seed": True,
                "modification_type": "verbatim_label",
                "licence": "CC-BY-4.0",
                "source_class": "cc_by_4_0",
                "segregation_flag": "none",
                "curation_status": "accepted",
                "decision_note": (
                    f"Wave-1 {'ICT branch' if uri in ict_uris else 'cross-domain'}; "
                    f"synthetic-corpus df={df.get(f'esco:{uri}', 0)} (dictionary-internal "
                    "basis, M23)."
                ),
            }
        )
    for label, note in COINED:
        key = f"jobindex:{normalize_surface(label)}"
        add_skill(key, label, "cross_domain", "jobindex_original")
        mappings.append(
            {
                "source": "jobindex",
                "source_version": str(dict_version),
                "upstream_concept_id": None,
                "upstream_label": None,
                "upstream_hierarchy_path": "",
                "concept_key": key,
                "include_in_seed": True,
                "modification_type": "coined",
                "licence": "JobIndex-original",
                "source_class": "jobindex_original",
                "segregation_flag": "none",
                "curation_status": "accepted",
                "decision_note": note
                + " Coined 2026-12-08 (CURATION_PLAN option b); no ESCO transversal text "
                "consulted for wording; no ISCO-derived content.",
            }
        )
    for uri in sorted(flagged):
        item = flagged[uri]
        mappings.append(
            {
                "source": "esco",
                "source_version": "1.2.1",
                "upstream_concept_id": uri,
                "upstream_label": item["label"],
                "upstream_hierarchy_path": item["hierarchy_path"],
                "concept_key": None,
                "include_in_seed": False,
                "modification_type": "verbatim_label",
                "licence": "CC-BY-SA-4.0"
                if item["flag"] == "transversal_cc_by_sa"
                else "CC-BY-4.0",
                "source_class": "cc_by_4_0",
                "segregation_flag": item["flag"],
                "curation_status": "rejected",
                "decision_note": "Segregation exclusion (D-3(c)/(d)); audit row only, never a "
                "skill.",
            }
        )

    # Immutable ID allocation (append-only registry).
    registry_path = BUILD / "id_registry.json"
    registry: dict[str, dict] = {}
    if registry_path.is_file():
        registry = {
            row["concept_key"]: row
            for row in json.loads(registry_path.read_text(encoding="utf-8"))["entries"]
        }
    ordered_keys = order_concept_keys(concept_keys)
    id_by_key = allocate_ids(concept_keys, registry, dict_version)

    for key in ordered_keys:
        meta = concept_keys[key]
        skills_out.append(
            {
                "skill_id": id_by_key[key],
                "label": meta["label"],
                "label_normalized": normalize_surface(meta["label"]),
                "domain": meta["domain"],
                "source_class": meta["source_class"],
                "wave_introduced": 1,
                "introduced_in": dict_version,
                "retired_in": None,
                "concept_key": key,
            }
        )
    skills_out.sort(key=lambda row: row["skill_id"])
    for row in mappings:
        row["skill_id"] = id_by_key.get(row["concept_key"]) if row["concept_key"] else None

    # Aliases.
    aliases_out: list[dict] = []
    for key in ordered_keys:
        meta = concept_keys[key]
        extra: list[tuple[str, str]] = []
        if key.startswith("esco:"):
            for alt in candidates[key[5:]]["alt_labels"]:
                extra.append((alt, "synonym"))
        elif key.startswith("onet:") and key[5:] in merges:
            esco_item = candidates[merges[key[5:]]]
            extra.append((esco_item["label"], "synonym"))
            for alt in esco_item["alt_labels"]:
                extra.append((alt, "synonym"))
        review = "single_reviewed" if key in pilot_reviewed else "auto_generated_pending"
        for alias in generate_aliases(key, meta["label"], extra):
            if (
                alias["surface_form_normalized"] in STOPLIST
                and alias["match_mode"] != "exact_case_sensitive"
            ):
                continue
            if alias["match_mode"] in ("context_required", "exact_case_sensitive"):
                alias_review = "auto_generated_pending"  # double review outstanding
            else:
                alias_review = review
            aliases_out.append(
                {
                    "skill_id": id_by_key[key],
                    "concept_key": key,
                    **alias,
                    "alias_source": "esco_alt_label"
                    if alias["alias_type"] == "synonym" and key.startswith("esco:")
                    else "jobindex_curated",
                    "introduced_in": dict_version,
                    "retired_in": None,
                    "review_status": alias_review,
                }
            )

    # Q6 ambiguity enforcement: multi-skill forms become context_required;
    # forms mixing exact_case_sensitive with other skills are stoplisted.
    by_form: dict[str, list[dict]] = defaultdict(list)
    for alias in aliases_out:
        by_form[alias["surface_form_normalized"]].append(alias)
    stoplisted_forms: list[dict] = [
        {"form": form, "reason": reason} for form, reason in sorted(STOPLIST.items())
    ]
    final_aliases: list[dict] = []
    for form in sorted(by_form):
        rows = by_form[form]
        skill_ids = {row["skill_id"] for row in rows}
        if len(skill_ids) > 1 and any(row["match_mode"] == "exact_case_sensitive" for row in rows):
            stoplisted_forms.append(
                {
                    "form": form,
                    "reason": "multi-skill form with exact_case_sensitive row; stoplisted for "
                    "Q6 safety",
                }
            )
            continue
        if len(skill_ids) > 1:
            for row in rows:
                row["match_mode"] = "context_required"
                row["context_rule_ref"] = row["context_rule_ref"] or "ambiguous-form"
                row["review_status"] = "auto_generated_pending"
        final_aliases.extend(rows)
    stoplisted_forms.sort(key=lambda row: row["form"])
    final_aliases.sort(key=lambda row: (row["skill_id"], row["surface_form_normalized"]))

    # Build gates Q1-Q6 (artefact equivalents of SCHEMA_DRAFT.md section 7).
    visible = {row["skill_id"] for row in skills_out}
    q1 = sum(
        1
        for row in mappings
        if row["skill_id"] in visible
        and (row["licence"] == "CC-BY-SA-4.0" or row["segregation_flag"] != "none")
    )
    provenance_ok = {
        row["skill_id"]
        for row in mappings
        if row["include_in_seed"]
        and row["licence"] in ("CC-BY-4.0", "JobIndex-original")
        and row["segregation_flag"] == "none"
    }
    q2 = len(visible - provenance_ok)
    q3 = sum(1 for row in mappings if row["include_in_seed"] and row["skill_id"] not in visible)
    q4 = sum(
        1
        for row in mappings
        if row["segregation_flag"] == "transversal_cc_by_sa" and not row["include_in_seed"]
    )
    q5 = sum(
        1
        for row in mappings
        if row["include_in_seed"] and row["segregation_flag"] == "isco08_derived"
    )
    final_by_form: dict[str, list[dict]] = defaultdict(list)
    for alias in final_aliases:
        final_by_form[alias["surface_form_normalized"]].append(alias)
    q6 = sum(
        1
        for rows in final_by_form.values()
        if len({row["skill_id"] for row in rows}) > 1
        and any(row["match_mode"] != "context_required" for row in rows)
    )
    gates = {"Q1": q1, "Q2": q2, "Q3": q3, "Q4": q4, "Q5": q5, "Q6": q6}
    gates_pass = q1 == 0 and q2 == 0 and q3 == 0 and q4 > 0 and q5 == 0 and q6 == 0

    pending = sum(
        1 for alias in final_aliases if alias["review_status"] == "auto_generated_pending"
    )
    single = sum(1 for alias in final_aliases if alias["review_status"] == "single_reviewed")
    activatable = gates_pass and pending == 0

    counts = {
        "esco_skills_harvested": len(esco_skills),
        "esco_transversal_excluded": transversal_count,
        "esco_isco_screen_flagged": isco_count,
        "esco_candidates": len(candidates),
        "esco_ict_branch_candidates": len(ict_uris),
        "esco_wave1_included": len(included_esco),
        "onet_distinct_technologies": len(onet_all),
        "onet_wave1_included": len(onet),
        "onet_deferred_wave2": len(deferred_onet),
        "onet_excluded_generic": len(excluded_onet),
        "cross_source_merges": len(merges),
        "ambiguous_merges_not_merged": len(ambiguous_merges),
        "coined_skills": len(COINED),
        "skills_total": len(skills_out),
        "aliases_total": len(final_aliases),
        "aliases_pending_review": pending,
        "aliases_single_reviewed": single,
        "aliases_double_reviewed": 0,
        "skills_by_source_class": dict(Counter(row["source_class"] for row in skills_out)),
        "aliases_by_match_mode": dict(Counter(row["match_mode"] for row in final_aliases)),
    }

    payload = {
        "dict_version": dict_version,
        "normalization_version": NORMALIZATION_VERSION,
        "esco_version": "1.2.1",
        "onet_version": "31.0",
        "skills": skills_out,
        "aliases": final_aliases,
        "mappings": mappings,
        "stoplist": stoplisted_forms,
        "counts": counts,
        "gates": gates,
    }
    artefact_bytes = (
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    ).encode("utf-8")
    artefact_path = BUILD / f"dictionary_v{dict_version}.json"
    artefact_path.write_bytes(artefact_bytes)

    registry_payload = {
        "registry_version": 1,
        "policy": "append-only; IDs never reused or renumbered; retirement is a flag in the "
        "dictionary artefact, never a registry deletion",
        "entries": sorted(registry.values(), key=lambda row: row["skill_id"]),
    }
    registry_bytes = (
        json.dumps(registry_payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    ).encode("utf-8")
    registry_path.write_bytes(registry_bytes)

    handoffs = {
        "boilerplate_stoplist.json": {
            "version": 1,
            "owner": "T1 dictionary build; behaviour owned by T2 extractor",
            "phrases": BOILERPLATE_PHRASES,
        },
        "negation_cues.json": {
            "version": 1,
            "owner": "T1 dictionary build; scope rules owned by T2 extractor",
            "contract": "A skill mention inside a negation scope does not emit evidence.",
            "cues": NEGATION_CUES,
        },
        "context_rules.json": {
            "version": 1,
            "owner": "T1 supplies dispositions and neighbour lists; T2 owns rule implementation",
            "rules": CONTEXT_RULES,
        },
        "ambiguity_dispositions.json": {
            "version": 1,
            "watchlist_context": WATCHLIST_CONTEXT,
            "qualified_forms": QUALIFIED_FORMS,
            "stoplist": stoplisted_forms,
        },
    }
    handoff_hashes: dict[str, str] = {}
    for name, content in handoffs.items():
        blob = (json.dumps(content, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode(
            "utf-8"
        )
        (HANDOFFS / name).write_bytes(blob)
        handoff_hashes[name] = sha256_bytes(blob)

    deferred_payload = {
        "version": 1,
        "criterion": f"O*NET technologies with <{ONET_MIN_OCCUPATIONS} occupation linkages and "
        "no hot/in-demand flag defer to wave 2 (wave-1 scope re-confirmation, "
        "CURATION_PLAN.md section 2.1)",
        "count": len(deferred_onet),
        "technologies": [
            {
                "normalized": key,
                "name": onet_all[key]["name"],
                "occupations": len(onet_all[key]["occupations"]),
            }
            for key in deferred_onet
        ],
    }
    (CURATION / "deferred_onet_wave2.json").write_text(
        json.dumps(deferred_payload, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )

    elapsed = time.monotonic() - started
    import os

    source_date_epoch = os.environ.get("SOURCE_DATE_EPOCH")
    built_utc = time.strftime(
        "%Y-%m-%d %H:%M UTC",
        time.gmtime(int(source_date_epoch)) if source_date_epoch else time.gmtime(),
    )
    manifest = {
        "dict_version": dict_version,
        "normalization_version": NORMALIZATION_VERSION,
        "esco_version": "1.2.1",
        "onet_version": "31.0",
        "built_utc": built_utc,
        "reproducible_build": "dictionary/registry/handoff bytes are hash-seed "
        "independent; set SOURCE_DATE_EPOCH for a byte-identical manifest",
        "frequency_basis": "dictionary-internal + seeded synthetic corpus (M23: no permitted "
        "real calibration captures yet); synthetic frequencies are not real-corpus evidence",
        "synthetic_corpus": {
            "postings": SYNTHETIC_POSTINGS,
            "seed": SEED,
            "ict_inclusion": "ICT branch membership (no synthetic df gate)",
            "cross_domain_df_threshold": CROSS_DOMAIN_DF_THRESHOLD,
            "onet_min_occupations_or_hot_or_in_demand": ONET_MIN_OCCUPATIONS,
        },
        "ict_branch_concept_uris": sorted(branches),
        "counts": counts,
        "gates": gates,
        "gates_pass": gates_pass,
        "activation": {
            "activatable": activatable,
            "verdict": "ACTIVATABLE" if activatable else "DO NOT ACTIVATE",
            "reason": "pending-review aliases remain in included skills"
            if pending
            else "all aliases reviewed",
            "pending_review_aliases": pending,
        },
        "artefacts": {
            artefact_path.name: {
                "sha256": sha256_bytes(artefact_bytes),
                "bytes": len(artefact_bytes),
            },
            registry_path.name: {
                "sha256": sha256_bytes(registry_bytes),
                "bytes": len(registry_bytes),
            },
            **{
                f"../handoffs/{name}": {"sha256": digest} for name, digest in handoff_hashes.items()
            },
        },
        "upstream_provenance": "../upstream/provenance/download_provenance.json",
    }
    (BUILD / "build_manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "counts": counts,
                "gates": gates,
                "gates_pass": gates_pass,
                "activatable": activatable,
                "elapsed_s": round(elapsed, 2),
            },
            indent=1,
        )
    )
    return 0 if gates_pass else 1


if __name__ == "__main__":
    sys.exit(main())
