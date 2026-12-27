# Prompt: bootstrap a repository with no CI

Use this prompt before the kit is adopted in a repository that has no CI.

---

You are adding a first test job to a repository that has none. This is R2, because it adds CI.

1. Discover how the project builds and tests. Read the build files and the README. Run nothing
   that the repository ships until you have read it.
2. Find the smallest command that proves the project builds. Find the smallest test command.
   If there are no tests, add one smoke test that builds the project and runs one real path.
3. Write a plan with `prompts/plan.md`. Name the job, its runner and its time limit.
4. Add `.github/workflows/ci.yml` with:
   - `on: pull_request` and `on: push` to the default branch, with no path filters,
   - `permissions: {}` at the top and `contents: read` on the job,
   - every action pinned to a full SHA with a version comment,
   - a `timeout-minutes` on the job.
5. Open a pull request. Wait for the job to go green.
6. Break the test once on purpose in a scratch commit. See the job go red. Revert the commit.
7. After it merges, adopt the kit in a separate pull request.
