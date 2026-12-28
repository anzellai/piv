import os

# The tests describe local runs. A CI host's own variables would change the mode piv detects.
for _k in list(os.environ):
    if _k == "CI" or _k.startswith(("GITHUB_", "GITLAB_", "CI_", "RUNNER_")):
        os.environ.pop(_k)
