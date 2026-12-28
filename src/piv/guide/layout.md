# Layout

Every PIV repository holds:
- `README.md`, `AGENTS.md` with the PIV block, `CLAUDE.md` holding `@AGENTS.md`
- `CHANGELOG.md` in the Keep a Changelog format, `SECURITY.md`
- `piv.toml`: the contract version, host, test commands, CI setup and exceptions
- `docs/plans/` for plans, `docs/decisions/` for decision records
- one CI shim: `.github/workflows/piv.yml` on GitHub, `.gitlab/piv.yml` on GitLab
- behaviour tests in `[test] behaviour_dir`, `tests/behaviour/` by default
- logic tests where the language keeps them

`piv adopt` writes the PIV files and creates missing layout files. `piv validate` checks them.
Never edit the PIV block or the shim by hand. Change `piv.toml` and run `piv adopt`.
