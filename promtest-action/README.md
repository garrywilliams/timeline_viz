# Promtest diagrams action

Draws the [promtool unit tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/) a pull request changes and posts them in one comment, updated on every push. Reviewers see each test as a diagram instead of having to picture `0+5x19` and `eval_time: 12m` in their heads:

- Each input series appears as a step chart.
- Expected samples appear on the series they describe.
- Expression and alert checks appear in lanes.
- Quiet stretches fold into breaks.

For a modified file, the comment shows the new diagram and, folded underneath, the one before the change.

## Usage

```yaml
# .github/workflows/promtest-diagrams.yml
name: Promtest diagrams
on:
  pull_request:
    paths: ["**/*.yml", "**/*.yaml"]

permissions:
  contents: write # push images to the timelineviz-diagrams branch
  pull-requests: write # post and update the comment

jobs:
  diagrams:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: garrywilliams/timeline_viz/promtest-action@main # or a release tag
        with:
          paths: |
            rules/**/*_test.yml
```

Without `paths`, every changed YAML file is read, and the ones that are promtool tests are drawn. A promtool test is a `tests:` list whose entries have `input_series`, `promql_expr_test` or `alert_rule_test`. Rule files and other YAML are skipped.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `paths` | every YAML file | Newline-separated globs on repository paths |
| `format` | `png` | `png` or `svg` |
| `images-branch` | `timelineviz-diagrams` | Where the images are stored, under `pr-<number>/<commit>/`. Created as an orphan branch on first use |
| `comment` | `true` | Post or update the pull request comment |
| `token` | `github.token` | Needs `contents: write` and `pull-requests: write` |
| `python-version` | `3.12` | Python used to run timelineviz |

Outputs: `files` (the number of test files drawn) and `report` (the path of the Markdown report). The report also goes to the job summary.

## How it works

1. **Install.** It installs timelineviz from the action's own revision, so `@v1.2.0` always draws with timelineviz 1.2.0.
2. **Render.** It runs `python -m timelineviz.promtest_report` on the pull request's base and head commits. This renders each changed test group, plus the base version for modified files, and writes `report.md`.
3. **Store.** It commits the images to `images-branch`. Images are linked with `https://github.com/<repo>/blob/<branch>/...?raw=true`, which also works in private repositories for people who can read the repository. Each push gets its own folder, so older comments keep their images.
4. **Comment.** It finds its earlier comment by a hidden marker and edits it, or posts a new one. If a later push no longer touches any promtool test, the comment says so.

**Forks:** a pull request from a fork gets a read-only token, so it can't push images or comment. The diagrams are attached to the run as an artifact, and the job summary lists them.

**Housekeeping:** the images branch grows by one folder per push that changes a promtool test. It's safe to delete the branch, or old `pr-*` folders, at any time; it's recreated on the next run, though older comments then lose their images.

## Locally

The same report works without GitHub:

```bash
pip install timelineviz
python -m timelineviz.promtest_report --base origin/main --head HEAD --out diagrams
open diagrams/report.md  # images are linked relative to the report
```
