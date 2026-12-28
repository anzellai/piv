# Tests

Two kinds, each with one command in `piv.toml` `[test]`:
- `logic`: small and fast. One process, no network, no disk outside a temp folder.
- `behaviour`: through the public surface: the CLI, the HTTP API, the UI or the library API.
  Services such as Postgres come from `[ci.services]`.

A command fails the check when it exits non-zero. `$PIV_OUT` names a folder for JUnit XML.
Write JUnit there when the tool can, so the host shows each test.

Examples:
- Rust: `cargo test --lib` and `cargo test --test '*'`
- JavaScript: `npm test` and `npx playwright test --reporter=junit`
- Python: `python -m pytest tests/logic --junitxml=$PIV_OUT/logic.xml`
- Go: `go test ./...`
- Sky: `sky test`

A missing kind needs an exception in `piv.toml` with a reason and an expiry date. `piv adopt`
writes one for 90 days when it finds none.
