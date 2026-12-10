#!/usr/bin/env python3
"""Download pinned upstream dictionary artefacts (Gate 2 workstream T1).

Sources (official only):
- ESCO v1.2.1 Skills pillar via the official ESCO web-service API
  (https://ec.europa.eu/esco/api). The portal file download requires an
  e-mail link flow; the API is the official programmatic access route for
  the same current dataset (v1.2.1 is the latest full version per the
  ESCO versions page snapshot taken by this script).
- O*NET Database 31.0 downloadable text files
  (https://www.onetcenter.org/dl_files/database/db_31_0_text.zip).
  In 31.0 the Technology Skills file is named "Software Skills.txt".

Writes artefacts + provenance JSON under data/skill_dictionary/upstream/.
Stdlib only. No database access.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / "data" / "skill_dictionary" / "upstream"
ESCO_API = "https://ec.europa.eu/esco/api"
ONET_ZIP_URL = "https://www.onetcenter.org/dl_files/database/db_31_0_text.zip"
USER_AGENT = "JobIndex dictionary build (Gate 2 T1); contact: repository THIRD-PARTY-NOTICES.md"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch(url: str, timeout: int = 90) -> bytes:
    if not url.startswith("https://"):
        raise ValueError(f"refusing non-https URL: {url}")
    last_error: Exception | None = None
    for attempt in range(5):
        try:
            request = urllib.request.Request(  # noqa: S310 - https enforced above
                url, headers={"User-Agent": USER_AGENT}
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - https enforced above
                return response.read()
        except Exception as error:  # retry transient API/network failures
            last_error = error
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"fetch failed after retries: {url}") from last_error


def fetch_json(url: str) -> dict:
    return json.loads(fetch(url).decode("utf-8"))


def download_onet(stamp: str) -> dict:
    print(f"O*NET: {ONET_ZIP_URL}")
    blob = fetch(ONET_ZIP_URL, timeout=300)
    zip_path = UPSTREAM / "onet" / "db_31_0_text.zip"
    zip_path.write_bytes(blob)
    members: dict[str, dict] = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = archive.namelist()
        print(f"  zip members: {len(names)}")
        for name in names:
            info = archive.getinfo(name)
            members[name] = {"bytes": info.file_size}
        software = [n for n in names if n.endswith("Software Skills.txt")]
        if not software:
            raise SystemExit(f"Software Skills.txt not found in zip: {names}")
        member = software[0]
        raw = archive.read(member)
    txt_path = UPSTREAM / "onet" / "Software Skills.txt"
    txt_path.write_bytes(raw)
    gz_path = UPSTREAM / "onet" / "Software Skills.txt.gz"
    with gzip.open(gz_path, "wb", compresslevel=9) as handle:
        handle.write(raw)
    rows = raw.decode("utf-8-sig").count("\n")
    return {
        "source": "USDOL/ETA via O*NET Resource Center",
        "dataset": "O*NET Database downloadable text files (Technology Skills = Software Skills "
        "in 31.0)",
        "version_pinned": "31.0",
        "download_urls": [ONET_ZIP_URL],
        "downloaded_utc": stamp,
        "files": [
            {"file": "db_31_0_text.zip", "bytes": len(blob), "sha256": sha256_bytes(blob)},
            {
                "file": "Software Skills.txt",
                "zip_member": member,
                "bytes": len(raw),
                "sha256": sha256_bytes(raw),
                "lines_incl_header": rows,
            },
        ],
        "zip_member_count": len(members),
        "licence": "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
        "scope": "Downloadable database files only; no OnLine scraping; no Career Exploration "
        "Tools content.",
        "developer_registration": "skipped - optional (D-3(e))",
    }


def esco_search_page(offset: int, limit: int = 100) -> dict:
    query = urllib.parse.urlencode(
        {"type": "skill", "language": "en", "limit": limit, "offset": offset, "full": "true"}
    )
    return fetch_json(f"{ESCO_API}/search?{query}")


def trim_skill(item: dict) -> dict:
    """Keep the English build-relevant fields (mirrors the en CSV scope)."""
    links = item.get("_links", {})
    keep_links = {}
    for key in (
        "isInScheme",
        "hasReuseLevel",
        "hasSkillType",
        "broaderSkill",
        "broaderHierarchyConcept",
    ):
        if key in links:
            keep_links[key] = [
                {"uri": entry.get("uri"), "title": entry.get("title")} for entry in links[key]
            ]
    return {
        "uri": item["uri"],
        "title": item.get("title"),
        "status": item.get("status"),
        "harvest_defect": item.get("harvest_defect"),
        "preferredLabel": {
            lang: item.get("preferredLabel", {}).get(lang) for lang in ("en", "en-us")
        },
        "alternativeLabel": {
            lang: item.get("alternativeLabel", {}).get(lang, []) for lang in ("en", "en-us")
        },
        "_links": keep_links,
    }


def download_esco_skills() -> tuple[int, list[dict]]:
    # ESCO API `offset` is a page index (the `next` link increments it by 1),
    # not an item offset.
    first = esco_search_page(0)
    total = int(first["total"])
    print(f"ESCO skills total (viewObsolete=false): {total}")

    def fetch_range(start: int, count: int) -> list[dict]:
        """Fetch items [start, start+count); split on upstream HTTP 500s.

        A few ESCO concepts break full serialization upstream (e.g. skill
        e30f51d6-c590-4e7d-9781-fff916e15ad8: duplicate hasSkillType ->
        HTTP 500 on full search and resource). Those fall back to the
        full=false record plus a harvest_defect marker; the build excludes
        them fail-closed because classification evidence is unavailable.
        """
        # API offset is a page index: page = start // count (start is
        # always aligned to count by construction and by halving).
        query = urllib.parse.urlencode(
            {
                "type": "skill",
                "language": "en",
                "limit": count,
                "offset": start // count,
                "full": "true",
            }
        )
        try:
            return fetch_json(f"{ESCO_API}/search?{query}")["_embedded"]["results"]
        except RuntimeError:
            if count == 1:
                fallback = urllib.parse.urlencode(
                    {
                        "type": "skill",
                        "language": "en",
                        "limit": 1,
                        "offset": start,
                        "full": "false",
                    }
                )
                item = fetch_json(f"{ESCO_API}/search?{fallback}")["_embedded"]["results"][0]
                item["harvest_defect"] = "upstream API HTTP 500 on full serialization"
                print(f"  harvest defect at index {start}: {item['uri']}")
                return [item]
            half = count // 2
            return fetch_range(start, half) + fetch_range(start + half, count - half)

    # Checkpoint per completed page so a transient API failure never
    # discards harvested pages; rerun resumes from the partial file.
    partial_path = UPSTREAM / "esco" / ".partial_esco_skills.jsonl"
    results: list[dict] = []
    if partial_path.is_file():
        for line in partial_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                results.append(json.loads(line))
        print(f"  resuming harvest from checkpoint: {len(results)} records")
    if not results:
        results = [trim_skill(item) for item in first["_embedded"]["results"]]
        with partial_path.open("a", encoding="utf-8") as handle:
            for item in results:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    page_index = len(results) // 100
    while len(results) < total:
        batch = fetch_range(page_index * 100, 100)
        if not batch:
            break
        trimmed = [trim_skill(item) for item in batch]
        results.extend(trimmed)
        with partial_path.open("a", encoding="utf-8") as handle:
            for item in trimmed:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
        page_index += 1
        if page_index % 20 == 0:
            print(f"  harvested {len(results)}/{total}")
        time.sleep(0.05)
    partial_path.unlink(missing_ok=True)
    return total, results


def fetch_concept(uri: str) -> dict:
    query = urllib.parse.urlencode({"uri": uri, "language": "en"})
    return fetch_json(f"{ESCO_API}/resource/concept?{query}")


def fetch_taxonomy(uri: str) -> dict:
    query = urllib.parse.urlencode({"uri": uri, "language": "en"})
    return fetch_json(f"{ESCO_API}/resource/taxonomy?{query}")


CONCEPT_CHECKPOINT = UPSTREAM / "esco" / ".partial_esco_concepts.jsonl"


def walk_concepts(seeds: list[str], follow_narrower_depth: int = 0) -> dict[str, dict]:
    """Fetch seed concepts and their broaderConcept chains.

    Narrower concepts are followed only to ``follow_narrower_depth``
    (used for the transversal-groups subtree and the S group level);
    the full hierarchy tree is not traversed. Fetched concepts are
    checkpointed per concept so an interrupted walk resumes.
    """
    seen: dict[str, dict] = {}
    if CONCEPT_CHECKPOINT.is_file():
        for line in CONCEPT_CHECKPOINT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                seen[item["uri"]] = item
    queue: list[tuple[str, int]] = [(uri, follow_narrower_depth) for uri in seeds]
    # Rebuild the frontier from checkpointed concepts.
    for concept in list(seen.values()):
        links = concept.get("_links", {})
        for item in links.get("broaderConcept", []):
            if item.get("uri") and item["uri"] not in seen:
                queue.append((item["uri"], 0))
        if follow_narrower_depth > 0:
            for item in links.get("narrowerConcept", []):
                if item.get("uri") and item["uri"] not in seen:
                    queue.append((item["uri"], follow_narrower_depth - 1))
    while queue:
        uri, narrower_budget = queue.pop()
        if uri in seen:
            continue
        try:
            concept = fetch_concept(uri)
        except RuntimeError:
            # Upstream concept serialization defect (observed S1.5.3);
            # record a stub so the walk and build stay fail-closed.
            print(f"  concept harvest defect: {uri}")
            concept = {
                "uri": uri,
                "title": uri.rsplit("/", 1)[-1],
                "harvest_defect": "upstream API HTTP 500",
                "_links": {},
            }
        seen[uri] = concept
        with CONCEPT_CHECKPOINT.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(concept, ensure_ascii=False, sort_keys=True) + "\n")
        links = concept.get("_links", {})
        for item in links.get("broaderConcept", []):
            target = item.get("uri")
            if target and target not in seen:
                queue.append((target, 0))
        if narrower_budget > 0:
            for item in links.get("narrowerConcept", []):
                target = item.get("uri")
                if target and target not in seen:
                    queue.append((target, narrower_budget - 1))
        time.sleep(0.02)
    return seen


def download_esco(stamp: str) -> dict:
    gz_path = UPSTREAM / "esco" / "esco_skills_v1.2.1.jsonl.gz"
    skills: list[dict] = []
    if gz_path.is_file():
        with gzip.open(gz_path, "rt", encoding="utf-8") as handle:
            skills = [json.loads(line) for line in handle if line.strip()]
    first = esco_search_page(0)
    total = int(first["total"])
    if len(skills) == total:
        print(f"ESCO skills: reusing completed harvest ({total} records)")
        raw = gz_path.read_bytes()
        raw = gzip.decompress(raw)
    else:
        total, skills = download_esco_skills()
        jsonl = "\n".join(json.dumps(item, ensure_ascii=False, sort_keys=True) for item in skills)
        raw = (jsonl + "\n").encode("utf-8")
        with gzip.open(gz_path, "wb", compresslevel=9) as handle:
            handle.write(raw)

    taxonomies = {}
    transversal_tops: list[str] = []
    hierarchy_tops: list[str] = []
    for scheme in ("skills-hierarchy", "skill-transversal-groups", "skills"):
        uri = f"http://data.europa.eu/esco/concept-scheme/{scheme}"
        tax = fetch_taxonomy(uri)
        taxonomies[scheme] = tax
        tops = [item["uri"] for item in tax.get("_links", {}).get("hasTopConcept", [])]
        if scheme == "skill-transversal-groups":
            transversal_tops = tops
        else:
            hierarchy_tops.extend(tops)
    hierarchy_uris = set()
    for skill in skills:
        for item in skill.get("_links", {}).get("broaderHierarchyConcept", []):
            hierarchy_uris.add(item["uri"])
    print(
        f"ESCO concept walk: {len(hierarchy_uris)} hierarchy URIs, {len(transversal_tops)} "
        "transversal tops"
    )
    concepts = walk_concepts(sorted(hierarchy_uris) + hierarchy_tops, follow_narrower_depth=0)
    concepts.update(walk_concepts(transversal_tops, follow_narrower_depth=6))
    concepts.update(walk_concepts(["http://data.europa.eu/esco/skill/S"], follow_narrower_depth=2))
    print(f"ESCO concepts fetched: {len(concepts)}")
    concept_jsonl = "\n".join(
        json.dumps(concepts[uri], ensure_ascii=False, sort_keys=True) for uri in sorted(concepts)
    )
    concept_raw = (concept_jsonl + "\n").encode("utf-8")
    concept_gz = UPSTREAM / "esco" / "esco_concepts_v1.2.1.jsonl.gz"
    with gzip.open(concept_gz, "wb", compresslevel=9) as handle:
        handle.write(concept_raw)
    CONCEPT_CHECKPOINT.unlink(missing_ok=True)
    tax_raw = json.dumps(taxonomies, ensure_ascii=False, sort_keys=True).encode("utf-8")
    (UPSTREAM / "esco" / "esco_taxonomies_v1.2.1.json").write_bytes(tax_raw)

    return {
        "source": "European Commission (ESCO)",
        "dataset": "ESCO Skills & Competences pillar via official ESCO web-service API (search "
        "type=skill, full=true, language=en) + concept/taxonomy resources",
        "version_pinned": "1.2.1 (latest full version per ESCO versions page snapshot; API "
        "serves the current dataset)",
        "download_urls": [
            f"{ESCO_API}/search?type=skill&language=en&limit=100"
            f"&offset=<page 0..{total // 100}>&full=true",
            f"{ESCO_API}/resource/concept?uri=<concept-uri>&language=en",
            f"{ESCO_API}/resource/taxonomy?uri=<scheme-uri>&language=en",
        ],
        "stored_fields_note": "Stored skill records keep English (en/en-us) labels and the link "
        "types the build consumes (isInScheme, hasReuseLevel, hasSkillType, broaderSkill, "
        "broaderHierarchyConcept), mirroring the English CSV download scope; the full "
        "multilingual API payload was not retained.",
        "downloaded_utc": stamp,
        "api_total_skills_view_obsolete_false": total,
        "files": [
            {
                "file": "esco_skills_v1.2.1.jsonl.gz",
                "bytes_gz": gz_path.stat().st_size,
                "bytes_raw": len(raw),
                "sha256_raw": sha256_bytes(raw),
                "records": len(skills),
            },
            {
                "file": "esco_concepts_v1.2.1.jsonl.gz",
                "bytes_gz": concept_gz.stat().st_size,
                "bytes_raw": len(concept_raw),
                "sha256_raw": sha256_bytes(concept_raw),
                "records": len(concepts),
            },
            {
                "file": "esco_taxonomies_v1.2.1.json",
                "bytes": len(tax_raw),
                "sha256": sha256_bytes(tax_raw),
            },
        ],
        "licence": "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) under Commission "
        "Decision 2011/833/EU; transversal hierarchy CC BY-SA 4.0 excluded at ingest",
        "scope": "Skills pillar only (search type=skill). Occupation pillar not ingested. "
        "Transversal concepts harvested only as segregation audit evidence and excluded "
        "from the dictionary.",
        "portal_file_download_note": "Portal CSV download requires accepting a privacy "
        "statement and an e-mailed link; the official API route was used instead. No "
        "unofficial mirror used.",
    }


def snapshot_licences(stamp: str) -> list[dict]:
    pages = {
        "esco_copyright_notice.html": "https://esco.ec.europa.eu/en/copyright-notice-esco-skills-competences",
        "esco_versions.html": "https://esco.ec.europa.eu/en/about-esco/escopedia/escopedia/esco-versions",
        "onet_license_db.html": "https://www.onetcenter.org/license_db.html",
        "cc_by_4.0_legalcode.html": "https://creativecommons.org/licenses/by/4.0/legalcode.en",
    }
    out = []
    for name, url in pages.items():
        blob = fetch(url, timeout=120)
        path = UPSTREAM / "provenance" / "licence_snapshots" / name
        path.write_bytes(blob)
        out.append(
            {
                "file": name,
                "url": url,
                "bytes": len(blob),
                "sha256": sha256_bytes(blob),
                "retrieved_utc": stamp,
            }
        )
        print(f"licence snapshot {name}: {len(blob)} bytes")
    return out


def main() -> int:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    onet = download_onet(stamp)
    esco = download_esco(stamp)
    licences = snapshot_licences(stamp)
    provenance = {
        "downloaded_utc": stamp,
        "onet": onet,
        "esco": esco,
        "licence_snapshots": licences,
    }
    path = UPSTREAM / "provenance" / "download_provenance.json"
    path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"provenance: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
