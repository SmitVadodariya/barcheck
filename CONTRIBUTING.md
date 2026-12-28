# Contributing

Reproduce a problem with a minimal **synthetic** CSV and include the command and expected report code. Do not attach broker exports, private price data, or credentials. Run the tests with:

    python3 -m unittest discover -s tests -v

Keep price comparisons exact and avoid adding network access or dependencies without a concrete need. Include regression tests for format and output changes.

## Testing with TanStack Source

GitHub runs the suite on Python 3.10, the minimum supported version.
[The Source workflow](.source/workflows/barcheck.ts) runs the same tests on
Python 3.13 for pull requests, pushes to `main` and manual runs. Its small
runner requests no outbound hosts or credentials. Use the bundled SEC snapshot
and mocked HTTP. Do not refresh the snapshot in CI.

To check a trusted checkout locally with the Source CLI and Python 3.13 on PATH:

    src ci plan --json
    src ci run barcheck offline --no-forge-cache

This uses the host Python. It does not enforce the hosted job's network policy.
On GitHub, **Actions → Source workflow check → Run workflow** performs those
steps without a Source login. It also runs on PRs touching Python, fixtures,
the catalog or workflow definitions, and on changes to the Source setup on
`main`. If installer verification fails, review the new installer and its
release signature checks before updating the SHA-256 in
[the GitHub job](.github/workflows/source-check.yml).

### Confirm hosted checks

1. Run `src repo view --json nameWithOwner` and confirm the intended repository.
   Check `src github-sync status` for a linked GitHub repository.
2. Run `src ci start barcheck --ref main`. Use `src ci runs` to match the run
   to the expected commit. Inspect failures with `src ci view <run> --log-failed`.
3. On a real pull request, verify `src ci runs --pr <number>` and
   `src ci checks <number>`. A local or manual pass cannot verify PR triggers.
   After hosted PR checks are reliable, remove the Python, fixture and catalog
   paths from the GitHub Source check to avoid running Python 3.13 twice.
   Keep the Python 3.10 compatibility check.
