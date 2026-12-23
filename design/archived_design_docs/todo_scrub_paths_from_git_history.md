# DONE on 23 December 2026: scrub local paths from git history

The history was rewritten with `git filter-repo` on a fresh clone and force-pushed
(`main` went from `5c1d100` to `78b03af`). Replaced: the py313 interpreter, env and
base-env paths, the gNATSGO folder on the D drive, and the personal SharePoint
citation links in old docstrings. Checked afterwards: no match for any of those
strings in any commit; commit subjects, authors and dates unchanged; the only tree
difference was one path in `status__22-dec-2026.md`. The commits had already been
pushed, so anyone with an older clone must re-clone. A mirror backup of the old
history (which still contains the strings) was kept outside the repository; delete
it when you no longer need it. The original plan follows, for reference.

---
# To do: scrub local paths from git history

Written 23 December 2026. The tracked files are already clean (see
`startup_here_12-23-2026.md`). The old paths still exist in earlier commits.
This note describes how to remove them with `git filter-repo`.

Nothing here has been done yet. Ask Kiro to help when you are ready; it can
build the replacement file and run the rewrite on a fresh clone, leaving the
working repo alone until you have checked the result.

## Before starting

* **Check whether the history was pushed.** `git log origin/main..HEAD` lists
  commits that have not been pushed. If the paths appear only in unpushed
  commits, scrub before pushing and nothing downstream is affected.
* **If it was pushed**, every commit hash changes. Anyone with a clone or fork
  has to re-clone. On GitHub, old commits can stay reachable through cached
  views or existing forks until you contact support, so a rewrite does not fully
  protect something already public.
* **Commit the current work first** (see the uncommitted list in
  `startup_here_12-23-2026.md`) and run the full test suite.
* **Find every path in history**, so none is missed:
  `git log -p --all -G"C:\\Users|D:\\"` shows each version of each file that
  mentioned a local path. Also check commit messages (`git log --all --format=%B`).

## Steps

1. **Back up:** `git clone --mirror <repo> <backup-folder>`.
2. **Install the tool:** `git-filter-repo` is on conda-forge. Put it in an
   environment you do not mind adding to, not the base env.
3. **Write a replacement file** outside the repo (`replacements.txt`). One rule
   per line, `literal==>replacement`. Put the longest, most specific strings
   first. Strings known so far (the old paths, which are the very text to
   remove):
   * the full `python.exe` path of the py313 env ==> `<py313-python>`
   * the py313 env folder ==> `<py313-env>`
   * the base miniforge folder ==> `<base-env>`
   * the gNATSGO data folder on the D drive ==> `<gnatsgo-folder>`
   * the personal SharePoint URL in the old `paths.py` docstring (a `regex:`
     rule works) ==> empty

   Take the exact strings from the history search above, or from the
   private steering file `~/.kiro/steering/python_environment.md`. Do not paste
   them into a file inside this repo.
4. **Rewrite a fresh clone:** `git filter-repo --replace-text replacements.txt`
   (add `--replace-message replacements.txt` if commit messages contain paths).
   The tool refuses to run on a non-fresh clone unless you add `--force`.
5. **Check:** search the rewritten history for each replaced string
   (`git log -p --all -S"<string>"`) and expect no hits. Run the full test
   suite.
6. **Restore the remote.** `filter-repo` removes `origin` on purpose. Add it
   back and force-push. Force-pushing is hard to reverse, so confirm the target
   branch and remote first.

## Other points

* Author name and e-mail in commits and in `pyproject.toml` are normal for a
  USGS repo. Changing commit authors needs a `--mailmap` file; do it only if the
  security reviewers ask.
* Keep the mirror backup until the rewritten repo has been checked and pushed.
* After the rewrite, old objects can linger in local clones until `git gc`
  prunes them. A fresh clone of the rewritten repo has none.
* Other open item: `examples/south_manitou/project_options.toml` is tracked and
  holds absolute paths. Decide whether to untrack it or write relative paths,
  and do that **before** the rewrite so the cleaned history is also clean going
  forward.
