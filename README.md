# piv

A small kit for Plan, Implement, Validate loops on GitHub.

It gives a repository a written method, prompts for fresh-context reviewers, and two CI
checks. `piv / rules` checks the method. `piv / scan` checks for new secrets and new
vulnerable dependencies. The kit is provider neutral. People and any coding agent can use it.

The method is in [PIV.md](PIV.md).

## What is in the kit

| Path | What it is |
| ---- | ---------- |
| `PIV.md` | The method. Synced into each repository as `.piv/PIV.md`. |
| `prompts/` | Prompts for a plan, a design review, a final review and a CI bootstrap. |
| `templates/` | A plan, a pull request body, `piv.toml`, the caller workflow and a Dependabot entry. |
| `runner/` | The runner. Python 3.11 standard library only. |
| `.github/workflows/piv.yml` | The reusable workflow. Jobs `rules` and `scan`. |
| `tests/` | Fixtures, mutants and structure tests for the kit itself. |

## Adopt the kit in a repository

1. Check that the repository has CI. If it has none, follow `prompts/bootstrap.md` first.
2. Add the topic `piv` to the repository. The topic selects it for kit updates. It grants
   nothing.
3. Open one pull request that adds:
   - `piv.toml`, from `templates/piv.toml`,
   - `.piv/PIV.md`, a copy of `PIV.md` at the release you pin,
   - a pointer block in `AGENTS.md`, from `templates/agents-block.md`, between
     `<!-- piv:begin -->` and `<!-- piv:end -->`,
   - `.github/workflows/piv.yml`, from `templates/caller.yml`, with the release SHA and tag filled in,
   - the Dependabot entry from `templates/dependabot.yml`, so Dependabot does not move the pin.
4. On a public repository, set fork run approval to all outside contributors:
   `gh api -X PUT repos/<owner>/<repo>/actions/permissions/fork-pr-contributor-approval -f approval_policy=all_external_contributors`.
5. Leave the checks advisory at first. Open a deliberate red pull request and see it go red.
6. Make `piv / rules` and `piv / scan` required checks. Bind them to GitHub Actions
   (app id 15368).
7. Open a second red pull request and see that it cannot merge.

The adoption pull request is R2, so it needs a plan and both review records.

## Update a repository

Kit releases are tags `v*`. A release tag is never moved or deleted.

Run sync on your own machine, once per release:

```sh
python3 -I runner/piv sync --login <you> --owner <you> --owner <your-org> --topic piv \
  --tag v1.1.0 --workdir /tmp/piv-sync --author-name "<name>" --author-email "<noreply mail>"
```

Sync makes a fresh clone of each selected repository and opens one pull request with the new
pin and the managed files together. It never pushes to a default branch and never merges.
A sync pull request whose managed files equal the released kit output is R0.
Add `--dry-run` to see the change first.

After a sync merges, rebase open branches. A branch made before the sync runs the new kit
against its old pin, so `workflow-pin` and `managed-files` fail until it is rebased.

## Audit

```sh
python3 -I runner/piv audit --login <you> --owner <you> --owner <your-org> --topic piv
```

The audit is read-only. For each selected repository it reports:

- a branch ruleset that does not require both checks, a pull request, no force push and no
  deletion,
- bypasses in the rule-suites API,
- a public repository without fork run approval for all outside contributors,
- a recent default-branch commit with no merged pull request,
- a merged pull request whose checks did not come from the kit at an allowed SHA.

Merge every pull request with `piv merge`. It runs the same check on that one pull request
and squash-merges only when it finds nothing. It merges only the head it checked.

```sh
python3 -I runner/piv merge --login <you> --repo <owner>/<name> --pr <n>
```

`piv audit --pr <n>` runs the same check without merging.

It exits 1 when a required check came from another workflow, another app, or a kit SHA that
is not an allowed release. A pull request may move the pin only to a newer release.
`--login` is required for `sync`, `audit` and `merge`. Each refuses to run under any other account.

## Check your terms before a push

Keep a private term list outside every repository. Never commit it, not even hashed.

```sh
python3 -I runner/piv terms --list <path to list> --repo .
```

It checks tracked files, all commit messages, and branch and tag names.
It fails on an empty list, because an empty list proves nothing.

## Limits

These limits matter most on a personal account.

- The kit repository does not carry the `piv` topic. Its own CI calls the workflow locally, so
  `piv audit` would always report it.
- Enforcement does not bind the owner's token. The owner can merge a red pull request, change
  a ruleset or push past a rule. Nothing in the kit can stop that. `piv audit` reports what it
  can see afterwards.
- A pull request can replace the caller workflow with a fake that reports the same check
  names. GitHub accepts it, because both come from GitHub Actions. The fake replaces the job
  that would catch it. `piv merge` runs `piv audit --pr <n>` first and refuses to merge it.
  A merge by any other route skips that check.
- A SHA pin can name a commit that exists only in a fork of the kit. The rules job and the
  audit accept only commits that a release tag points at.
- A review record proves that a trusted account posted a verdict. It does not prove that a
  fresh reviewer wrote it.
- A private repository owned by an organisation on a free plan cannot use rulesets. There the
  checks are advisory.
- Fork pull requests in private repositories do not run workflows by default.
- `pull_request_target` is not used. GitHub blocks it by default in public repositories.

## Develop the kit

```sh
python3 -I runner/piv selftest -v
python3 -I tests/mutants.py
python3 -I tests/workflows.py
python3 -I -m unittest discover -s tests -p 'test_*.py' -t .
```

Each check has a passing and a failing fixture in `tests/fixtures/`. Each rule has a mutant in
`tests/mutants.py`, and the fixtures must catch every mutant.

## Licence

Apache License 2.0. See [LICENSE](LICENSE).
