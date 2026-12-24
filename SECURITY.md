# Security Policy

## Scope

`exact` is a static linter. It parses Python source into an AST and inspects
numeric literals; it does not import, execute, or evaluate the code it scans or
the settings it reads from `pyproject.toml`, and it makes no network calls. It
runs `git` when asked for `--changed-only`. Its only runtime dependency is
`mpmath` (and `tomli` on Python 3.10).

It should be safe to run on code you don't trust. Please report anything that
breaks that: a source file, a `pyproject.toml`, or a file name that makes
`exact` run code or write to a file it wasn't asked to fix. A crafted file that
makes it crash, hang, or use excessive resources (a denial of service against a
CI pipeline) counts too.

## Supported versions

Fixes go into the latest release. Versions before 0.3.0 should not be run on
untrusted repositories: with `--fix`, a crafted `suggestion` in the scanned
project's `[tool.exact.constants]` could execute code.

## A note on "magic constants as backdoors"

A natural question this tool raises: could a truncated constant be a deliberate
backdoor rather than a typo? In practice, no - and understanding why is useful.
A backdoor needs a reliable, controllable effect, but the perturbation from a
truncated float constant is typically orders of magnitude below the working
precision of the surrounding computation (e.g. ~1e-10 against float32's ~1e-7),
so it cannot reliably control anything. It is also trivially greppable and
resolves cleanly to a famous constant - the opposite of what an attacker with
commit access, who has far better options, would choose. `exact` surfaces these
as *anomalies* and is honest that the overwhelmingly likely explanation is
human transcription, not malice. See the "backdoor" discussion in the
false-positive audit for the full reasoning.

## Reporting a vulnerability

Please use GitHub's private ["Report a vulnerability"](https://github.com/keithadler/magic-float-linter/security/advisories/new)
flow rather than a public issue, so a fix can ship before details are public.
Include the input that triggers the problem and what you observed. This is a
spare-time project, so response may take a few days; thank you for your
patience.
