"""`piv.toml`: the repository's PIV settings. Unknown keys are errors, so a typo cannot hide."""

import dataclasses
import datetime
import re
import tomllib

from . import CONTRACT
from .util import PivError

PATH = "piv.toml"
HOSTS = ("github", "gitlab")
SERVICE_NAME = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
# Images are pinned by digest, so a moved tag cannot change what CI runs.
IMAGE = re.compile(r"^[a-z0-9./_-]+(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$")


@dataclasses.dataclass
class Service:
    name: str
    image: str
    env: dict[str, str]
    ports: list[int]


@dataclasses.dataclass
class Exception_:
    rule: str
    reason: str
    expires: datetime.date
    path: str | None = None


@dataclasses.dataclass
class Settings:
    contract: str = CONTRACT
    host: str = "github"
    branch: str = "main"
    stack: str = ""
    test_logic: str = ""
    test_behaviour: str = ""
    behaviour_dir: str = "tests/behaviour"
    # Check names of the repository's own CI jobs that run its tests. `piv protect` requires them.
    checks: list[str] = dataclasses.field(default_factory=list)
    # The workflow files that report those checks. The upgrade job may start only these.
    workflows: list[str] = dataclasses.field(default_factory=list)
    setup: list[str] = dataclasses.field(default_factory=list)
    env: dict[str, str] = dataclasses.field(default_factory=dict)
    timeout: int = 30
    services: list[Service] = dataclasses.field(default_factory=list)
    high_risk: list[str] = dataclasses.field(default_factory=list)
    # Markdown files that are web site source. Their links that start with "/" are site routes.
    site: list[str] = dataclasses.field(default_factory=list)
    title_max: int = 100
    no_attribution: bool = False
    dast_url: str = ""
    exceptions: list[Exception_] = dataclasses.field(default_factory=list)
    kit_self: bool = False

    def excepted(self, key: str, path: str | None = None, today=None) -> bool:
        today = today or datetime.date.today()
        for e in self.exceptions:
            if e.expires < today:
                continue
            if (e.rule == key or key.startswith(e.rule + ".")) and (e.path is None or e.path == path):
                return True
        return False


TOP = {"contract", "host", "branch", "stack", "test", "ci", "paths", "commits", "dast",
       "exception", "kit"}
SECTIONS = {
    "test": {"logic", "behaviour", "behaviour_dir", "checks", "workflows"},
    "ci": {"setup", "env", "timeout", "services"},
    "paths": {"high_risk", "site"},
    "commits": {"title_max", "no_attribution"},
    "dast": {"url"},
    "kit": {"self"},
}


def _str(v, where):
    if not isinstance(v, str):
        raise PivError(f"piv.toml: {where} must be a string")
    return v


def _list(v, where):
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise PivError(f"piv.toml: {where} must be a list of strings")
    return list(v)


def _env(v, where):
    if not isinstance(v, dict):
        raise PivError(f"piv.toml: {where} must be a table")
    out = {}
    for k, val in v.items():
        if not ENV_NAME.match(k):
            raise PivError(f"piv.toml: {where}.{k} is not a valid variable name")
        if not isinstance(val, str) or "\n" in val:
            raise PivError(f"piv.toml: {where}.{k} must be a one-line string")
        out[k] = val
    return out


def parse(text: bytes | str | None) -> Settings:
    if text is None:
        return Settings()
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PivError(f"piv.toml: {e}") from e
    unknown = set(data) - TOP
    if unknown:
        raise PivError(f"piv.toml: unknown key {sorted(unknown)[0]!r}")
    for sec, keys in SECTIONS.items():
        if sec in data:
            if not isinstance(data[sec], dict):
                raise PivError(f"piv.toml: [{sec}] must be a table")
            bad = set(data[sec]) - keys
            if bad:
                raise PivError(f"piv.toml: unknown key {sec}.{sorted(bad)[0]}")
    s = Settings()
    s.contract = _str(data.get("contract", CONTRACT), "contract")
    s.host = _str(data.get("host", "github"), "host")
    if s.host not in HOSTS:
        raise PivError(f"piv.toml: host must be one of {', '.join(HOSTS)}")
    s.branch = _str(data.get("branch", "main"), "branch")
    if not re.match(r"^[A-Za-z0-9._/-]{1,100}$", s.branch):
        raise PivError("piv.toml: branch is not a valid branch name")
    s.stack = _str(data.get("stack", ""), "stack")
    t = data.get("test", {})
    s.test_logic = _str(t.get("logic", ""), "test.logic")
    s.test_behaviour = _str(t.get("behaviour", ""), "test.behaviour")
    s.behaviour_dir = _str(t.get("behaviour_dir", "tests/behaviour"), "test.behaviour_dir").strip("/")
    s.checks = _list(t.get("checks", []), "test.checks")
    if any(not c.strip() or c == "piv/validate" for c in s.checks):
        raise PivError("piv.toml: test.checks must name the repository's own test jobs")
    s.workflows = _list(t.get("workflows", []), "test.workflows")
    if any("/" in w or not w.endswith((".yml", ".yaml")) for w in s.workflows):
        raise PivError("piv.toml: test.workflows names files in .github/workflows, such as ci.yml")
    if s.checks and not s.workflows:
        raise PivError("piv.toml: test.checks needs test.workflows, the files that report them")
    c = data.get("ci", {})
    s.setup = _list(c.get("setup", []), "ci.setup")
    s.env = _env(c.get("env", {}), "ci.env")
    timeout = c.get("timeout", 30)
    if not isinstance(timeout, int) or not 5 <= timeout <= 120:
        raise PivError("piv.toml: ci.timeout must be minutes from 5 to 120")
    s.timeout = timeout
    services = c.get("services", {})
    if not isinstance(services, dict):
        raise PivError("piv.toml: ci.services must be a table")
    for name, svc in sorted(services.items()):
        if not SERVICE_NAME.match(name) or not isinstance(svc, dict):
            raise PivError(f"piv.toml: ci.services.{name} is not valid")
        bad = set(svc) - {"image", "env", "ports"}
        if bad:
            raise PivError(f"piv.toml: unknown key ci.services.{name}.{sorted(bad)[0]}")
        image = _str(svc.get("image", ""), f"ci.services.{name}.image")
        if not IMAGE.match(image):
            raise PivError(f"piv.toml: ci.services.{name}.image must be pinned by @sha256 digest")
        ports = svc.get("ports", [])
        if not isinstance(ports, list) or not all(isinstance(p, int) and 0 < p < 65536 for p in ports):
            raise PivError(f"piv.toml: ci.services.{name}.ports must be a list of port numbers")
        s.services.append(Service(name, image, _env(svc.get("env", {}), f"ci.services.{name}.env"), ports))
    s.high_risk = _list(data.get("paths", {}).get("high_risk", []), "paths.high_risk")
    s.site = _list(data.get("paths", {}).get("site", []), "paths.site")
    cm = data.get("commits", {})
    title_max = cm.get("title_max", 100)
    if not isinstance(title_max, int) or isinstance(title_max, bool) or not 50 <= title_max <= 200:
        raise PivError("piv.toml: commits.title_max must be a number from 50 to 200")
    s.title_max = title_max
    na = cm.get("no_attribution", False)
    if not isinstance(na, bool):
        raise PivError("piv.toml: commits.no_attribution must be true or false")
    s.no_attribution = na
    s.dast_url = _str(data.get("dast", {}).get("url", ""), "dast.url")
    if s.dast_url and not re.match(r"^https?://[^\s\"']+$", s.dast_url):
        raise PivError("piv.toml: dast.url must be an http or https URL")
    for i, e in enumerate(data.get("exception", [])):
        if not isinstance(e, dict):
            raise PivError(f"piv.toml: exception {i + 1} must be a table")
        bad = set(e) - {"rule", "reason", "expires", "path"}
        if bad:
            raise PivError(f"piv.toml: unknown key exception.{sorted(bad)[0]}")
        exp = e.get("expires")
        if not isinstance(exp, datetime.date) or isinstance(exp, datetime.datetime):
            raise PivError(f"piv.toml: exception {i + 1} needs expires = YYYY-MM-DD")
        reason = _str(e.get("reason", ""), "exception.reason")
        if not reason.strip():
            raise PivError(f"piv.toml: exception {i + 1} needs a reason")
        path = e.get("path")
        s.exceptions.append(Exception_(_str(e.get("rule", ""), "exception.rule"), reason, exp,
                                       _str(path, "exception.path") if path is not None else None))
    s.kit_self = bool(data.get("kit", {}).get("self", False))
    return s


def _q(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump(s: Settings) -> str:
    """The canonical piv.toml text. `piv adopt` writes it, so every repository reads alike."""
    lines = [
        "# PIV settings. https://github.com/anzellai/piv",
        "# A change to this file needs a plan and both reviews. Run `piv adopt` after editing it.",
        f"contract = {_q(s.contract)}",
        f"host = {_q(s.host)}",
        f"branch = {_q(s.branch)}",
        f"stack = {_q(s.stack)}",
        "",
        "[test]",
        "# Logic tests: one process, no network or disk. Behaviour tests: through the public surface.",
        f"logic = {_q(s.test_logic)}",
        f"behaviour = {_q(s.test_behaviour)}",
        f"behaviour_dir = {_q(s.behaviour_dir)}",
        "# Check names of this repository's own CI jobs that run its tests. They become required.",
        "checks = [" + ", ".join(_q(x) for x in s.checks) + "]",
        "# The workflow files that report those checks. They must run on every pull request.",
        "workflows = [" + ", ".join(_q(x) for x in s.workflows) + "]",
        "",
        "[ci]",
        "# Shell commands that install the toolchain before the tests.",
        "setup = [" + ", ".join(_q(x) for x in s.setup) + "]",
        f"timeout = {s.timeout}",
    ]
    if s.env:
        lines.append("env = { " + ", ".join(f"{k} = {_q(v)}" for k, v in sorted(s.env.items())) + " }")
    for svc in s.services:
        lines += ["", f"[ci.services.{svc.name}]", f"image = {_q(svc.image)}"]
        if svc.env:
            lines.append("env = { " + ", ".join(f"{k} = {_q(v)}" for k, v in sorted(svc.env.items())) + " }")
        if svc.ports:
            lines.append("ports = [" + ", ".join(str(p) for p in svc.ports) + "]")
    lines += ["", "[paths]", "# More paths that need a plan and both reviews.",
              "high_risk = [" + ", ".join(_q(x) for x in s.high_risk) + "]"]
    if s.site:
        lines += ["# Markdown site source. Links that start with / there are app routes, not files.",
                  "site = [" + ", ".join(_q(x) for x in s.site) + "]"]
    lines += ["", "[commits]", f"title_max = {s.title_max}",
              f"no_attribution = {'true' if s.no_attribution else 'false'}"]
    if s.dast_url:
        lines += ["", "[dast]", f"url = {_q(s.dast_url)}"]
    if s.kit_self:
        lines += ["", "[kit]", "self = true"]
    for e in s.exceptions:
        lines += ["", "[[exception]]", f"rule = {_q(e.rule)}"]
        if e.path:
            lines.append(f"path = {_q(e.path)}")
        lines += [f"reason = {_q(e.reason)}", f"expires = {e.expires.isoformat()}"]
    return "\n".join(lines) + "\n"
