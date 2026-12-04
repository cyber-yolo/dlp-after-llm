# Contributing

This is a single-maintainer research benchmark, run with the same discipline as a team repository.

1. Open or pick an issue. Every change is traceable to an issue.
2. Branch from `main` using `type/<issue>-short-slug`: `feat/`, `fix/`, `docs/`, `test/`, `chore/`, `run/`.
3. Commit with Conventional Commits and a scope: `protocol`, `corpus`, `bench`, `results`, `analysis`, `ci` (`feat(bench): add D1 IBAN pattern with mod-97 check`).
4. Open a PR, complete the checklist, wait for CI to pass.
5. Self-review after at least one pause (review the diff the next day, not in the same session).
6. Squash-merge. Update `CHANGELOG.md` when the change is user-visible.

## Method rules

- The protocol is committed before the pilot runs, and frozen as `protocol-v1.0` before the confirmatory campaign. After the freeze, every change goes to `protocol/DEVIATIONS.md` with its date, reason and impact.
- Pilot outputs are labelled PILOT and are never presented as results.
- No figure without its 95% confidence interval and n.
- No claim about a commercial DLP product, and no ranking of models in the main text.
- No adversarial prompts and no catalogue of phrasings that evade detection.
