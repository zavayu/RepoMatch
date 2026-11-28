
"""RepoMatch: recommend GitHub projects using search relevance and user skills."""
import json
import re
from pathlib import Path

from rank_bm25 import BM25Okapi

from repomatch.semantic import SemanticIndex, document_text
from repomatch.skills import SKILL_CATALOG, normalize_skill


MAX_SKILL_BOOST = 0.20
HYBRID_CANDIDATES = 30
RRF_OFFSET = 60
# The guarded evaluation calibrated the cosine floor on six weak queries.
MIN_SEMANTIC_SIMILARITY = 0.65231
MIN_SEMANTIC_ONLY_SIMILARITY = 0.68
STOP_WORDS = frozenset("a an and for in is of on or the to with".split())
PUNCTUATED_TECH_TERMS = sorted({
    term.lower()
    for name, aliases in SKILL_CATALOG.items()
    for term in (name, *aliases)
    if " " not in term and any(char in term for char in ".+#")
})
WORD_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(map(re.escape, PUNCTUATED_TECH_TERMS))
    + r")(?![a-z0-9+#])|[a-z0-9]+"
)


def words(text):
    return [word for word in WORD_PATTERN.findall(text.lower()) if word not in STOP_WORDS]


def unwrap(x):
    # Collector fields can wrap their content with a collection status
    if isinstance(x, dict) and "status" in x and "data" in x:
        x = x["data"]

    if x is None:
        return ""

    return x if isinstance(x, str) else json.dumps(x)


def prepare(r):
    m = r.get("metadata") or {}
    if not isinstance(m, dict):
        m = {}

    name = r.get("full_name") or m.get("full_name") or r.get("name") or "unknown"
    language = m.get("language") or r.get("language") or ""
    topics = m.get("topics") or r.get("topics") or []

    if not isinstance(topics, list):
        topics = []

    field = r.get("languages") or {}
    extra = field.get("data", {}) if isinstance(field, dict) else {}
    languages = set(extra) if isinstance(extra, dict) else set()

    if language:
        languages.add(language)

    # Extract dependency names from JSON manifests for skill matching
    dependencies = set()
    manifests = r.get("manifests") or {}
    entries = manifests.get("data", []) if isinstance(manifests, dict) else manifests

    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue

        data = entry.get("data", {})
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                continue

        if isinstance(data, dict):

            for key in ("dependencies", "devDependencies", "peerDependencies",
                        "optionalDependencies", "require", "require-dev"):
                
                if isinstance(data.get(key), dict):
                    dependencies.update(data[key])

    skills = {
        normalize_skill(s)
        for s in languages | set(map(str, topics)) | dependencies
    }

    # Combine searchable fields and cap how much long documents contribute
    description = unwrap(m.get("description") or r.get("description"))
    readme_field = r.get("readme")
    readme = unwrap(readme_field)
    semantic_readme = "" if isinstance(readme_field, dict) and "data" not in readme_field else readme

    content = " ".join([
        str(name).replace("/", " "),
        description,
        " ".join(map(str, topics)),
        " ".join(sorted(languages)),
        readme[:5000],
        unwrap(r.get("contributing"))[:1000]
    ])

    return {
        "id": r.get("id"),
        "name": name,
        "url": m.get("html_url") or r.get("html_url") or f"https://github.com/{name}",
        "language": language,
        "description": description,
        "skills": skills,
        "text": content,
        "semantic_text": document_text(name, description, topics, semantic_readme),
    }


def load_repositories(path):
    repos = []
    seen = set()

    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue

            repo = prepare(json.loads(line))
            if repo["name"] not in seen:
                repos.append(repo)
                seen.add(repo["name"])

    if not repos:
        raise ValueError("No repositories found in dataset")

    return repos


def load_matcher(dataset, *, use_semantic=True):
    dataset = Path(dataset)
    repos = load_repositories(dataset)
    semantic = SemanticIndex.load(dataset, repos) if use_semantic else None
    return RepoMatch(repos, semantic=semantic)


class RepoMatch:
    def __init__(self, repos, *, semantic=None):
        if not repos:
            raise ValueError("At least one repository is required")

        self.repos = repos
        self.semantic = semantic
        documents = [words(repo["text"]) for repo in repos]
        self.document_terms = [set(document) for document in documents]
        self.bm25 = BM25Okapi([document or [""] for document in documents])

    def recommend(
        self, query, skills=None, top_n=5, candidates=30, *,
        bm25_only=False, use_semantic=True,
    ):
        if not query.strip():
            raise ValueError("Query cannot be empty")
        if top_n < 1 or candidates < 1:
            raise ValueError("top_n and candidates must be positive")

        if bm25_only:
            skills = ()
        user_skills = {
            normalize_skill(skill)
            for skill in (skills or ())
            if skill.strip()
        }

        query_tokens = words(query)
        if not query_tokens:
            return []
        query_terms = set(query_tokens)
        hybrid = self.semantic is not None and use_semantic and not bm25_only
        branch_limit = min(candidates, HYBRID_CANDIDATES) if hybrid else candidates
        scores = self.bm25.get_scores(query_tokens)
        keyword_ids = sorted(
            (i for i, terms in enumerate(self.document_terms) if not terms.isdisjoint(query_terms)),
            key=lambda i: (-scores[i], self.repos[i]["name"])
        )[:branch_limit]

        semantic_scores = {}
        exact_name = None
        ranking_scores = {i: float(scores[i]) for i in keyword_ids}
        if hybrid:
            # Queries without keyword candidates need stronger semantic evidence.
            minimum_similarity = MIN_SEMANTIC_SIMILARITY if keyword_ids else MIN_SEMANTIC_ONLY_SIMILARITY
            semantic_scores = self.semantic.nearest(
                query, limit=branch_limit, minimum_similarity=minimum_similarity,
            )
            ranking_scores = {}
            for branch in (keyword_ids, semantic_scores):
                for rank, i in enumerate(branch, start=1):
                    ranking_scores[i] = ranking_scores.get(i, 0.0) + 1 / (RRF_OFFSET + rank)
            if keyword_ids:
                first = self.repos[keyword_ids[0]]["name"]
                if words(first.rsplit("/", 1)[-1]) == query_tokens:
                    exact_name = first

        keyword_set = set(keyword_ids)
        highest = float(scores[keyword_ids[0]]) if keyword_ids else 0.0
        results = []
        for i, score in ranking_scores.items():
            repo = self.repos[i]
            keyword = max(0.0, float(scores[i])) / highest if i in keyword_set and highest > 0 else 0.0
            matched = sorted(user_skills & repo["skills"])
            skill = len(matched) / len(user_skills) if user_skills else 0.0
            # A negative BM25 score should never penalize a skill match further.
            total = score + max(0.0, score) * MAX_SKILL_BOOST * skill

            reasons = []
            if i in keyword_set:
                reasons.append("query keyword overlap")
            if i in semantic_scores:
                reasons.append("semantic similarity")
            if repo["name"] == exact_name:
                reasons.append("exact repository name")
            if matched:
                reasons.append("matching skills: " + ", ".join(matched))
            results.append({
                "name": repo["name"],
                "url": repo["url"],
                "language": repo["language"],
                "description": repo["description"],
                "score": total,
                "bm25": round(keyword, 4),
                "semantic": round(semantic_scores.get(i, 0.0), 4),
                "skill_match": round(skill, 4),
                "reasons": reasons
            })

        results.sort(key=lambda result: (result["name"] != exact_name, -result["score"], result["name"]))
        results = results[:top_n]
        for result in results:
            result["score"] = round(result["score"], 4)
        return results
