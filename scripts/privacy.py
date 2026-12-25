"""Best-effort filtering for local excerpts. A human-readable review is still required."""
import re


_RULES = [
    r"(?i)(?:--(?:token|api[-_]key|password|secret)(?:=|\s+)|[?&](?:token|key|signature)=)\S+",
    r"(?i)(?:https?|ssh|ftp|file)://[^\s<>]+",
    r"(?i)(?:密码|口令|密钥|令牌)\s*(?:是|为|[:=：])\s*\S+",
    r"(?i)(?:\b(?:\d{1,3}\.){3}\d{1,3}\b)",
    r"(?is)-----BEGIN [\w ]*PRIVATE KEY-----.*?(?:-----END [\w ]*PRIVATE KEY-----|\Z)",
    r"(?i)\b(?:https?|ssh)://[^\s/]+:[^\s/]+@[^\s]+",
    r"""(?i)(?<![a-z])(?:cookie|authorization|proxy-authorization)['"]?\s*[:=：][^\n]+""",
    r"(?i)\b(?:Bearer|Basic)\s+[\w.+/~=-]{6,}",
    r"""(?ix)(?<![a-z0-9_-])(?:[a-z0-9_-]*[_-])?(?:api[ _-]?key|secret(?:[ _-]?key)?|password|passwd|pwd|
        token|key|access[ _-]?key|密钥|口令|密码|令牌)
        ["']?\s*(?:[:=：]|是|为)\s*(?:"[^"\n]*"|'[^'\n]*'|[^\s,，。;；]+)""",
    r"\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza)[a-zA-Z0-9_-]{8,}",
    r"\beyJ[\w-]+\.eyJ[\w-]+\.[\w-]+",
    r"(?<![\w.%+-])[\w.%+-]+@[\w.-]+\.[a-zA-Z]{2,}",
    r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d(?:[ -]?\d{4}){2}(?!\d)",
    r"(?<!\d)\d{17}[\dXx](?!\d)",
    r"(?i)(?:[a-z]:[/\\]users|/home|/users)[/\\][^/\\\s]+",
    r"(?i)data:[^\s,]+;base64,[a-z0-9+/=]+",
]
PATTERNS = [re.compile(pattern) for pattern in _RULES]


def redact(text):
    for pattern in PATTERNS:
        text = pattern.sub("[已隐去]", text)
    return text


def clean(text):
    """Discard injected desktop context and code before clipping or displaying."""
    text = re.sub(r"(?is)^\s*# AGENTS\.md instructions for [^\n]*\s*<INSTRUCTIONS>.*?</INSTRUCTIONS>", "", text)
    text = re.sub(r"(?is)<(environment_context|turn_aborted|permissions instructions|skills_instructions|subagent_notification|skill)>.*?</\1>", "", text)
    text = text.strip()
    if text.startswith(("# AGENTS.md instructions for ", "<INSTRUCTIONS>", "<user_shell_command>",
                        "<environment_context>", "<subagent_notification>", "<skill>")):
        return ""
    text = re.sub(r"(?s)\x60{3}.*?(?:\x60{3}|\Z)", " [代码略] ", text)
    return " ".join(redact(text).split())


def clip(text, limit=300):
    if len(text) <= limit:
        return text
    return text[:limit * 2 // 3] + " …[节选]… " + text[-(limit // 3):]
