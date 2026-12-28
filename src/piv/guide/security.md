# Security stages

| Stage | Tool | Blocks on a change when |
|---|---|---|
| secrets | Betterleaks, redacted | any finding in the new commits |
| deps | osv-scanner | a new vulnerability with severity 7.0 or more |
| sast | Opengrep with PIV's rule set | a new ERROR finding |
| ci | zizmor and actionlint | a new high finding or a new lint error |
| containers | hadolint | a new error |
| docs | PIV's link check | a broken relative link in a changed file |
| sbom | Syft, CycloneDX | never; written on the default branch to `piv-out/` |
| dast | ZAP baseline, opt-in with `[dast] url` | never; weekly report |

On the default branch every stage reports and nothing blocks except `conform`.
Every scanner is pinned by version and SHA-256 and cached. Exceptions live in `piv.toml` with a
reason and an expiry date.
