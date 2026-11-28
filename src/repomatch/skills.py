"""Skill names and aliases shared by résumé import and repository matching."""

import re


SKILL_CATALOG = {
    "AWS": ("Amazon Web Services",),
    "Azure": ("Microsoft Azure",),
    "Bash": (),
    "C": ("C programming", "C language"),
    "C#": ("C Sharp",),
    "C++": ("CPP",),
    "CSS": (),
    "Django": (),
    "Docker": (),
    "Express": ("Express.js", "ExpressJS"),
    "FastAPI": (),
    "Flask": (),
    "Git": (),
    "GitHub Actions": ("github-actions",),
    "Go": ("Golang", "Go programming"),
    "Google Cloud": ("GCP", "Google Cloud Platform"),
    "gRPC": (),
    "Haskell": (),
    "HTML": ("HTML5",),
    "Java": (),
    "JavaScript": ("JS",),
    "Kafka": ("Apache Kafka",),
    "Kotlin": (),
    "Kubernetes": ("K8s",),
    "Linux": (),
    "MongoDB": ("Mongo",),
    "MySQL": (),
    "Node.js": ("NodeJS", "node-js"),
    "NumPy": (),
    "OCI": ("Oracle Cloud Infrastructure",),
    "pandas": (),
    "PHP": (),
    "PostgreSQL": ("Postgres",),
    "Python": (),
    "PyTorch": (),
    "R": ("R programming", "R language"),
    "React": ("React.js", "ReactJS"),
    "React Native": ("react-native",),
    "Redis": (),
    "Ruby": (),
    "Rust": ("Rustlang",),
    "scikit-learn": ("sklearn",),
    "Spring Boot": ("spring-boot",),
    "SQL": (),
    "SQLite": (),
    "Svelte": (),
    "Swift": (),
    "Tailwind CSS": ("TailwindCSS", "tailwind-css"),
    "TensorFlow": (),
    "Terraform": (),
    "TypeScript": ("TS",),
    "Vite": (),
    "Vue": ("Vue.js", "VueJS"),
    ".NET": ("dotnet",),
}


def _skill_key(skill: str) -> str:
    return skill.strip().lower().replace("_", "-")


_SKILL_NAMES = {
    _skill_key(term): name
    for name, aliases in SKILL_CATALOG.items()
    for term in (name, *aliases)
}
_BARE_AMBIGUOUS = {"c", "go", "r"}
_SKILL_PATTERN = re.compile(
    r"(?<![\w.#+-])(?:"
    + "|".join(
        re.escape(term)
        for term in sorted(_SKILL_NAMES.keys() - _BARE_AMBIGUOUS, key=len, reverse=True)
    )
    + r")(?![\w#+-]|\.\w)"
)
# Short names are reliable in a comma-separated list or after a skills label.
_SHORT_SKILL_PATTERN = re.compile(
    r"(?:\b(?:[Ss]kills|[Ll]anguages):|,)\s*(C|Go|R)(?=\s*(?:[,;|]|$))",
    re.MULTILINE,
)


def normalize_skill(skill: str) -> str:
    key = _skill_key(skill)
    return _skill_key(_SKILL_NAMES.get(key, key))


def extract_skills(text: str) -> list[str]:
    matches = {match.group() for match in _SKILL_PATTERN.finditer(" ".join(text.lower().split()))}
    matches.update(match.group(1) for match in _SHORT_SKILL_PATTERN.finditer(text))
    return sorted({_SKILL_NAMES[_skill_key(term)] for term in matches}, key=str.casefold)
