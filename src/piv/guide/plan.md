# Plan template

Copy this to `docs/plans/YYYY-MM-DD-slug.md`. Keep it short. Plain sentences.

    # <Title>

    Type: feat | refactor | perf | <type>!

    ## Goal
    One paragraph: what changes for whom, and why now.

    ## Facts
    What you checked in the code, with file paths.

    ## Design
    The change, in numbered decisions.

    ## Risks and rollback
    What can break and how to undo it.

    ## Tests
    The behaviour tests and logic tests that prove it, written first.

    ## Done criteria
    Commands that pass when the work is done.

    ## Progress log
    Dated notes. Text below this heading does not void the design approval.

The design review covers everything above `## Progress log`. Any edit above it needs a new
design review.
