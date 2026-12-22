## Upcoming changes

These breaking changes are coming in a future release. This notice is
repeated in every release until each one ships.

- **Minimum Python becomes 3.11.5 or newer.** Python 3.9 and 3.10 are end
  of life, and Python 3.11.0 to 3.11.4 won't be supported either. The
  release before the change is the last one that installs on them; pin
  that version to stay on it. (#43)
- **The repository is renamed `jgstew/bigfix_prefetch` →
  `jgstew/bigfix-prefetch`.** GitHub redirects the old URLs, including git
  remotes. The PyPI name `bigfix-prefetch` doesn't change (PyPI already
  treats `bigfix_prefetch` and `bigfix-prefetch` as the same name), and the
  import name stays `bigfix_prefetch`. (#20)
- **The default branch is renamed `master` → `main`.** GitHub redirects
  web links to `master`, but not raw file URLs or git commands that name
  `master`: update anything that fetches `master` by name (for example
  `pip install git+https://github.com/jgstew/bigfix_prefetch@master` or a
  raw.githubusercontent.com link). Update a local clone with:

  ```bash
  git branch -m master main
  git fetch origin
  git branch -u origin/main main
  git remote set-head origin -a
  ```

  (#43)
