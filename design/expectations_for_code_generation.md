# Expectations for code generation

* prefer simple and explicit to clever and compact, always
* prefer python written using the PEP-8 style guide when possible, and unless contradicted by other preferences in this document
* prefer longer, more expressive variable names to short, possibly confusing names
* need to generate complete documentation using Google-style docstrings for all significant functions and classes
* use Python's pathlib to other pathing solutions in Python
* use typing hints always
* use the modern (Python 3.10+) typing syntax consistently: `X | None` instead of `Optional[X]`, `A | B` instead of `Union[A, B]`, built-in `list`, `dict`, `tuple`, `set` instead of `typing.List`, `Dict`, `Tuple`, `Set`, and import `Iterable`, `Sequence`, `Callable` from `collections.abc`, not `typing`. Do not import `Optional`, `Union`, `List`, `Dict` or `Tuple` from `typing`.
* generate clear tests for all significant functions
* prefer working in small, easily (human) digestible steps to complicated multistep approaches
* prefer long, expressive CONSTANTS to magic numbers (example: use PI = 3.141592654 rather than just plopping pi in as a number)
* prefer Python fstrings to enable more concise and readable string formatting
* keep the repository self-contained: do not point at files elsewhere on a local drive. If reference material is needed, copy it into the repo (when licensing allows).
* keep personal details (names, e-mail addresses, local paths, URLs of personal cloud storage) out of code, comments, and documents, including design notes and status memos. Make such settings configurable through environment variables.

# Expectations for CLI interactions

* use the existing mamba env py313 for python code execution
* the location of the py313 env and how to invoke it are kept in private Kiro steering (`~/.kiro/steering/python_environment.md`), not in this repository. Never write that path into a file in this repository.
* never use a bare `python` or `pytest`: the base env lacks `pyarrow` (see `DEVELOPMENT.md`)
* do not attempt to load (e.g. 'pip install') packages into the base python environment
* project dependencies belong in `pyproject.toml`
* remember that we are on Windows using Powershell; do not expect Linux commands to work
* because we are on Windows, escaping of quotes, concatenations, and line continuations: && is likely to fail. Use separate commands.
* PLEASE write a short Python script instead of working directly with Powershell or DOS CLI. Failure to do this will almost always end with:
  "PowerShell doesn't accept &&. Per the project's own guidance (prefer a short Python script over fragile shell chaining
  on Windows), let me write a tiny temp verification script and run it."
* PowerShell gotchas: `>` redirection writes UTF-16; `Set-Content -Encoding utf8` adds a BOM; heredocs do not work; `python -` waits for stdin and hangs the shell; .NET file calls resolve relative paths from a different folder than the shell's current folder (use absolute paths). Set `PYTHONIOENCODING=utf-8` when printing special characters.
* before calling work done, run `ruff check` and `pytest` using the py313 interpreter
* `ruff` is installed in the py313 env as a standalone program, not as a Python module: `python -m ruff` fails. Its location is in private Kiro steering, not in this repository.
* do not commit, push, or change git configuration unless the user asks
