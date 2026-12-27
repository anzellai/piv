import re

from . import Finding, check

TOOLS = r"(?:claude|anthropic|copilot|openai|chatgpt|codex|cursor|gemini|devin|aider|windsurf|codeium|tabnine|amazon q|jules)"
PATTERNS = [
    (re.compile(rf"^\s*co-authored-by:.*\b{TOOLS}\b", re.I | re.M), "a co-author trailer names an AI tool"),
    (re.compile(r"^\s*co-authored-by:.*noreply@anthropic\.com", re.I | re.M), "a co-author trailer names an AI tool"),
    (re.compile(r"^\s*(?:assisted|generated|written)-by:", re.I | re.M), "an AI assistance trailer"),
    (re.compile(rf"generated (?:with|by|using) \[?[^\n]{{0,40}}?\b{TOOLS}\b", re.I), "a `generated with` line"),
    (re.compile(r"\U0001F916\s*generated", re.I), "a `generated with` line"),
    (re.compile(r"https?://(?:www\.)?claude\.ai/(?:code|chat|share)/\S+", re.I), "an AI session link"),
    (re.compile(r"https?://(?:www\.)?(?:chatgpt\.com|chat\.openai\.com)/(?:share|c)/\S+", re.I), "an AI session link"),
    (re.compile(r"https?://(?:www\.)?gemini\.google\.com/(?:share|app)/\S+", re.I), "an AI session link"),
    (re.compile(r"https?://(?:www\.)?(?:cursor\.com|devin\.ai)/\S*(?:agents?|sessions?)/\S+", re.I), "an AI session link"),
]


def problems(text: str) -> list[str]:
    return sorted({why for rx, why in PATTERNS if rx.search(text or "")})


@check("no-ai-attribution")
def run(ctx):
    findings = []
    for c in ctx.commits():
        for why in problems(c.message):
            findings.append(Finding("no-ai-attribution", f"commit {c.sha[:12]} has {why}"))
    if ctx.pr.number is not None:
        for why in problems(ctx.pr.title + "\n" + ctx.pr.body):
            findings.append(Finding("no-ai-attribution", f"pull request text has {why}"))
    return findings
