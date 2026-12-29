# Release checklist

For the maintainer. Work through this list from the top, and stop if a step fails.

## Check

- [ ] The **Tests** workflow is green for the commit you want to release.
- [ ] The [hardware checklist](hardware-testing.md) was completed on a real board with this commit.
      If not, the release notes must say so.
- [ ] The tables in [compatibility.md](compatibility.md) and the README state only what was tested.
- [ ] The dates and links in [compatibility.md](compatibility.md) are still right.
- [ ] No password, token or private address is in the repository. This command should find only
      examples and tests:
      `git grep -nIE '(password|token) *= *"[^"]+"'`

## Prepare

- [ ] Set `__version__` in `src/orangenas/__init__.py`, for example `0.1.0`.
- [ ] In [CHANGELOG.md](../CHANGELOG.md), rename "Unreleased" to the version and date.
- [ ] Commit both, and wait for the tests again.

## Publish

- [ ] Create the tag: `git tag --annotate v0.1.0 --message "OrangeNAS 0.1.0"`
- [ ] Push it: `git push origin v0.1.0`
- [ ] On GitHub, create a release from the tag. Copy the changelog section, and list the known
      limitations. Mark it as a pre-release until it was tested on real hardware.

## Afterwards

- [ ] Follow [installation.md](installation.md) on a clean system, starting from the release.
- [ ] Set `__version__` to the next version with `.dev0`, and add a new "Unreleased" section.
