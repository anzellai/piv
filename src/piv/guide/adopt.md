# Adopt

From any start, new, existing or on an older PIV:

    curl -fsSLo piv.pyz https://raw.githubusercontent.com/anzellai/piv/dist/v1/piv.pyz
    python3 -I piv.pyz adopt

Then:
1. Fill `[test] logic` and `[test] behaviour` in `piv.toml`, and `[ci] setup` for the toolchain.
2. Run `python3 -I piv.pyz adopt` again to render the shim.
   If some Markdown files are web site source, list them in `[paths] site`. In those files the
   link check skips links that start with `/`. `content/*` covers every file below `content/`,
   and a bare name such as `README.md` covers every file with that name.
3. Remove CI workflows that only ran the same tests. Keep release and deploy workflows.
4. Commit as `ci: adopt PIV <contract>` with a plan and both reviews.
5. After it merges, the owner runs `python3 -I piv.pyz protect` once to require `piv/validate`.

From PIV 1.1, adopt removes `.piv/`, replaces the PIV block and the reusable-workflow caller,
and keeps `title_max` and the R2 paths.

Upgrades: kit changes reach every repository through `piv.pyz` on the next CI run. A change to
the repository files bumps the contract. The weekly job on GitHub opens and merges the upgrade
pull request when only non-workflow files change. Otherwise the next agent task runs
`piv adopt`.
