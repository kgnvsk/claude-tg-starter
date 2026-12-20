#!/usr/bin/env python3
"""Identify a failed step hidden by a successful Bash wrapper. Never echo tool data."""
import re

# Match a program in command position, not a reference inside "cat" or "grep".
PROGRAM = re.compile(
    r"(?:^|[;&|\n])[ \t]*(?:\w+=[^\s;&|]*[ \t]+)*(?:timeout[ \t]+[0-9.]+[smh]?[ \t]+)?(?:xvfb-run[ \t]+-a[ \t]+)?"
    r"(?:[\w./~$-]+/)?(python(?:3(?:\.\d+)?)?|node|codex-image-(?:generate|cutout))(?=\s|$)"
)

PLAN = (
    "This login cannot use GPT Image. Do not retry, change logins, send the file elsewhere or run local models. "
    "Explain the limitation and finish any independent work with approved existing files."
)
MISSING = (
    "A Python step failed despite a successful shell status. Check which interpreter ran and test the missing "
    "import in an appropriate existing ~/.venvs environment. Reuse it if available. Do not install packages "
    "blindly. Check what already succeeded, fix only the failed step and verify its actual output."
)
FETCH = (
    "A fetch failed despite a successful shell status. Check whether the prior operation already succeeded "
    "and whether its result exists. Recover the existing result through an authorized route and verify it "
    "before starting another job. Do not repeat sends or publications, bypass access controls or change providers."
)
IMAGE = (
    "No generated image was returned. Check the actual output file and run "
    "~/bin/codex-image-generate --check-availability without a photo. Do not repeat the same job, send the "
    "photo to another service or run a local model. Report the exact blocker if it cannot be resolved."
)


def failure(command, *outputs):
    """Return a fixed internal hint only for a matching command and concrete evidence."""
    if not isinstance(command, str):
        return None
    streams = [s for s in outputs if isinstance(s, str) and s]
    if not any(marker in s for s in streams for marker in
               ("ModuleNotFoundError:", "Error: Failed to fetch", "codex-image-result:", "codex-image-generate:")):
        return None
    # Do not mistake a log reader's quoted search pattern for a program.
    command = re.sub(r"'[^'\n]*'|\"[^\"\n]*\"", "''", command)
    programs = set(PROGRAM.findall(command))
    if any(p.startswith("codex-image-") for p in programs):
        if any("codex-image-generate: Codex бачить цей вхід як ChatGPT Free." in s for s in streams):
            return PLAN
        if any("codex-image-result: no generated image artifact found" in s for s in streams):
            return IMAGE
    if "node" in programs and any(re.search(r"(?:^|[ \t])(?:Type)?Error: Failed to fetch\b", s, re.M) for s in streams):
        return FETCH
    if any(p.startswith("python") for p in programs):
        if any("Traceback (most recent call last):" in s and
               re.search(r"^ModuleNotFoundError: No module named ['\"][\w.]+['\"]", s, re.M) for s in streams):
            return MISSING
    return None
