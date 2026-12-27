"""Settings come from the BASE commit only. A pull request cannot relax its own rules.

Repository settings add to the kit defaults. They cannot remove a hard rule.
"""

import tomllib
from dataclasses import dataclass, field

CONFIG_PATH = "piv.toml"

# Paths that are always R2. A repository can add to this list, never remove from it.
HARD_R2 = (
    ".github/**",
    "piv.toml",
    ".piv/**",
    "CODEOWNERS",
    "**/.gitleaks*",
    "**/osv-scanner*.toml",
    ".gitattributes",
    ".gitmodules",
    ".pre-commit-config.yaml",
    # Agent settings can run commands on the owner's machine through hooks.
    "**/.claude/settings*.json",
    "**/.claude/hooks/**",
)

# Agent instruction files. They steer an unattended loop, so they are never R0. A repository
# cannot lower them, because R0 globs do not apply to them.
HARD_R1 = (
    "**/AGENTS.md", "**/CLAUDE.md", "**/GEMINI.md", ".cursorrules",
    "**/.claude/**", "**/.agents/**", "**/.codex/**", "**/.gemini/**", "**/.cursor/**",
)

# The longest commit or pull request title, in characters. A repository may set its own.
DEFAULT_TITLE_MAX = 100

DEFAULT_R0 = ("**/*.md", "docs/**", "LICENSE", "LICENSE.*", "NOTICE")

# Dependency manifests and lock files. A bot pull request that touches only these is R0.
DEPENDENCY_FILES = (
    "Cargo.toml", "Cargo.lock", "package.json", "package-lock.json", "pnpm-lock.yaml",
    "yarn.lock", "bun.lockb", "go.mod", "go.sum", "requirements*.txt", "poetry.lock",
    "uv.lock", "pyproject.toml", "Pipfile.lock", "Gemfile", "Gemfile.lock", "flake.lock",
    "elm.json", "Package.resolved", "Package.swift", "composer.lock", "mix.lock",
)

DEPENDENCY_BOTS = ("dependabot[bot]", "renovate[bot]")

SECRET_FILES = (
    ".env", ".env.*", ".envrc", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore",
    "id_rsa", "id_rsa.*", "id_dsa", "id_ecdsa", "id_ed25519", "id_ed25519.*", ".netrc",
    ".npmrc", ".pypirc", "credentials.json", "service-account*.json", "*.tfvars",
)

DEFAULT_SECRET_ALLOW = (
    "**/.env.example", "**/.env.*.example", "**/.env.sample", "**/.env.template",
)

MAIL_SAFE_DOMAINS = (
    "example.com", "example.org", "example.net", "users.noreply.github.com",
    "noreply.github.com", "localhost",
)
MAIL_SAFE_SUFFIXES = (".example", ".test", ".invalid", ".localhost", ".local")

# COLLABORATOR is left out on purpose. It includes read-only collaborators.
# Only the owner, by association. MEMBER includes read-only organisation members, so an
# organisation lists its reviewers by login in `[review] trusted`.
TRUSTED_ASSOCIATIONS = ("OWNER",)


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    r0: tuple = DEFAULT_R0
    r2: tuple = HARD_R2
    plan_dir: str = "docs/plans"
    checks_off: frozenset = frozenset()
    prose: bool = False
    title_max: int = DEFAULT_TITLE_MAX
    secret_allow: tuple = DEFAULT_SECRET_ALLOW
    mail_allow: tuple = ()
    trusted: tuple = ()
    text_exclude: tuple = ()
    kit_repository: str = "anzellai/piv"
    raw: dict = field(default_factory=dict)

    def enabled(self, name: str) -> bool:
        if name == "prose":
            return self.prose and name not in self.checks_off
        return name not in self.checks_off


# Checks that a repository may never turn off.
HARD_CHECKS = frozenset({
    "tier", "workflow-pin", "managed-files", "review-record", "tracked-secrets", "commit-title",
    "scan-suppression",
})


def _strings(table: dict, key: str, where: str) -> tuple:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where}.{key} must be a list of strings")
    return tuple(value)


def load(repo, base: str) -> Config:
    """Read piv.toml from the base commit. Never from the pull request head."""
    raw = repo.show(base, CONFIG_PATH)
    return parse(raw.decode() if raw else None)


def parse(text: str | None) -> Config:
    if text is None:
        return Config()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"piv.toml does not parse: {exc}") from exc
    known = {"piv", "tier", "plan", "checks", "secrets", "mail", "review", "text"}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"piv.toml has unknown tables: {', '.join(sorted(unknown))}")
    cfg = Config(raw=data)
    tier = data.get("tier", {})
    cfg.r0 = DEFAULT_R0 + _strings(tier, "r0", "tier")
    cfg.r2 = HARD_R2 + _strings(tier, "r2", "tier")
    plan = data.get("plan", {})
    if "dir" in plan:
        if not isinstance(plan["dir"], str) or not plan["dir"].strip("/"):
            raise ConfigError("plan.dir must be a non-empty string")
        cfg.plan_dir = plan["dir"].strip("/")
    checks = data.get("checks", {})
    off = set(_strings(checks, "off", "checks"))
    hard = off & HARD_CHECKS
    if hard:
        raise ConfigError(f"checks.off cannot turn off hard checks: {', '.join(sorted(hard))}")
    cfg.checks_off = frozenset(off)
    prose = checks.get("prose", False)
    if not isinstance(prose, bool):
        raise ConfigError("checks.prose must be true or false")
    cfg.prose = prose
    title_max = checks.get("title_max", DEFAULT_TITLE_MAX)
    # A TOML true is the whole number 1 here, so the range alone rejects it.
    if not isinstance(title_max, int) or not 50 <= title_max <= 200:
        raise ConfigError("checks.title_max must be a whole number from 50 to 200")
    cfg.title_max = title_max
    cfg.secret_allow = DEFAULT_SECRET_ALLOW + _strings(data.get("secrets", {}), "allow", "secrets")
    cfg.mail_allow = _strings(data.get("mail", {}), "allow", "mail")
    cfg.trusted = _strings(data.get("review", {}), "trusted", "review")
    cfg.text_exclude = _strings(data.get("text", {}), "exclude", "text")
    return cfg
