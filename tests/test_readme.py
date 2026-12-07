"""The README's disclaimer, as aws-samples requires it, in a section of its own, word for word, and the list it links
to."""

import re
from pathlib import Path

README = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
LIMITATIONS = Path(__file__).resolve().parents[1] / "docs" / "limitations.md"
DISCLAIMER = (
    "**This is sample code, not a production-ready artifact.** It is provided for demonstration and learning purposes "
    "only. You should not use it in your production accounts, or on production or other critical data. You are "
    "responsible for testing, securing and optimizing it as appropriate for production-grade use, based on your own "
    "quality-control practices and standards, before you deploy it for real users."
)


def test_the_disclaimer_section_holds_the_disclaimer_word_for_word():
    assert re.search(r"^## Disclaimer$", README, re.M)
    section = README.split("\n## Disclaimer\n", 1)[1].split("\n## ", 1)[0]
    lines = section.strip("\n").splitlines()
    assert lines[0] == "> [!IMPORTANT]"  # the section is the callout
    text = " ".join(line.removeprefix(">").strip() for line in lines[1:] if line.startswith(">"))
    assert DISCLAIMER in text and "[Before production](#before-production)" in text


def test_before_production_lists_what_a_real_deployment_adds():
    section = README.split("\n## Before production\n", 1)[1].split("\n## ", 1)[0].lower()
    for item in ("tracing", "redact", "mfa", "plus", "threat protection", "vpc", "srp", "passwordless"):
        assert item in section, item
    assert re.search(r"^## Before production$", README, re.M)


#: The base image's open findings, as the image's scan on push gave them on 2026-12-02: the README names each one.
OPEN_FINDINGS = (
    "CVE-2026-76642",
    "CVE-2026-78408",
    "CVE-2026-78409",
    "CVE-2026-78410",
    "CVE-2026-3184",
    "CVE-2026-135901",
    "CVE-2026-91094",
    "CVE-2026-124851",
    "CVE-2026-120666",
)


def test_the_known_limitations_name_what_the_sample_does_not_do_yet():
    section = LIMITATIONS.read_text(encoding="utf-8")
    for item in (
        "No real system is bound",
        "ships a fictional in-process system",
        *OPEN_FINDINGS,
        "Password sign-in",
        "One region",
        "Tracing is off",
    ):
        assert item in section, item
    status = README.split("\n## Status\n", 1)[1].split("\n## ", 1)[0]
    assert "](docs/limitations.md)" in status and "](#before-production)" in status
