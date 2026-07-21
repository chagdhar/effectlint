# Releasing

1. Update the version in `pyproject.toml` and `effectlint/__init__.py`.
2. Add the release date and changes to `CHANGELOG.md`.
3. Run `scripts/release-check.sh`.
4. Commit the release changes.
5. Create an annotated tag: `git tag -a vX.Y.Z -m "EffectLint vX.Y.Z"`.
6. Push the branch and tag.
7. Verify the release workflow artifacts.
8. Configure a PyPI Trusted Publisher before running the optional publish workflow.

Never publish from an uncommitted or failing worktree.
