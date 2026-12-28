# piv

Plan, implement, validate. One checker, `piv`, makes every repository work the same way with
any AI agent, on GitHub or GitLab.

## PIV 1.2

Start in any repository, new, existing or on PIV 1.1:

    curl -fsSLo piv.pyz https://raw.githubusercontent.com/anzellai/piv/dist/v1/piv.pyz
    python3 -I piv.pyz adopt

`piv adopt` writes four things: a PIV block in `AGENTS.md`, an `@AGENTS.md` import in
`CLAUDE.md`, `piv.toml` and one CI shim. It also creates `docs/plans/`, `docs/decisions/`,
`CHANGELOG.md` and `SECURITY.md` when they are missing. Then `python3 -I piv.pyz guide` gives
the method.

The shim runs one required check, `piv/validate`. It verifies the signature of `piv.pyz`, runs
the repository's tests from `piv.toml` and then `piv validate`:

- `conform`: the PIV files match the contract exactly, so repositories stay alike.
- `review`: the change type, the plan and the review records the change needs.
- security: Betterleaks, osv-scanner, Opengrep, zizmor, actionlint and hadolint. On a change
  only new findings block. Syft writes an SBOM on the default branch. ZAP runs weekly when
  `[dast] url` is set.

Updates need no release step. Each merge to `main` publishes a signed `piv.pyz` to the `v1`
channel on the `dist` branch, and every repository runs it on its next CI run. A change to the
repository files raises the contract version. `piv adopt` applies it. On GitHub a weekly job
opens and merges that upgrade pull request when only non-workflow files change.

Limits:
- A pull request can change its own CI file. `conform` reports it, but a personal account has
  no central enforcement.
- Review records prove that a review ran and what it read. Anyone who can push can write one.
- The local SHA-256 check of `piv.pyz` is weaker than the signature check in CI.
- `piv protect` turns on "Allow GitHub Actions to create and approve pull requests", which the
  weekly upgrade job needs. GitHub has one setting for both.
- On GitLab, "Pipelines must succeed" and a weekly schedule are set by hand once per project.

The design is in `docs/plans/2026-12-28-piv-1-2.md`. The program is in `src/piv/`. Build it
with `python3 -I build.py`.

## PIV 1.1

PIV 1.1 was a reusable workflow pinned by tag. Repositories that still pin `v1.1.0` keep
working, because they fetch the runner at that commit. `piv adopt` moves a 1.1 repository to
1.2 in one pull request.

## Kit development

- Tests: `PIV_REQUIRE_SCANNERS=1 python3 -I -m unittest discover -s tests -p 'test_*.py' -t .`
- Build: `python3 -I build.py`
- The kit checks itself with a `piv.pyz` built from the same commit (`[kit] self = true`).
- Before a push, `python3 -I scripts/terms.py --list <private list>` checks for private terms.
