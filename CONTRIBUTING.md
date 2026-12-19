# Contributing

Corrections and bug reports are welcome. A report is most useful when it includes the command you ran, the input, what you expected, and what happened.

1. Open an issue or a pull request.
2. Run the quickstart in the README, then the full suite: `python3 -m unittest discover -s tests -v`. It needs Python 3.12 or newer and no network.
3. Keep the claim lock's guarantee intact: two agents must never both hold the same claim.
4. Add a CHANGELOG.md entry under Unreleased for behavior changes.

Security problems go through [SECURITY.md](SECURITY.md), not a public issue.

By contributing you agree your change is released under the MIT license in `LICENSE`.
