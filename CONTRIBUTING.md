# Contributing

## What you need

Ubuntu 24.04 or similar, with `bash`, `git`, ShellCheck, ruff, pytest, Python
3.12 or later, and the controller's two libraries from apt:

```sh
sudo apt install shellcheck python3-pytest python3-jwt python3-cryptography
pipx install ruff
```

The versions CI uses are pinned in
[`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Run the checks

```sh
python3 tools/check.py
```

It runs ShellCheck, `ruff check`, `ruff format --check`, pytest and the
installer's dry run. It exits 1 when a check fails or a tool or library is
missing. CI runs the same command in a job named `check`, then actionlint and
gitleaks.

## Keep estate details out

No hostnames, addresses, account names or repository names of a real setup go
into this repository. Templates use `KEY=[placeholder: what goes here]`, and
examples use the documentation ranges of RFC 5737 and names such as
`example-owner`. Keys (`*.pem`, `*.key`) and filled config files (`*.env`) are
ignored by git; never force them in.

A scan catches the rest. List your own private strings, one per line, in
`.git/info/estate-patterns`, which is never committed, then opt in to the
pre-push hook once per clone:

```sh
git config core.hooksPath tools/hooks
```

The hook refuses a push whose commits hold one of them. The one exception is the
name of the GitHub account that owns `origin`, in the author and committer lines
of commits made with its noreply address. To scan the tracked files by hand:

```sh
python3 tools/check.py --estate-patterns .git/info/estate-patterns
```

## Writing tests

- Tests are pytest, in `tests/`. Shell scripts are tested the same way, by
  running them as subprocesses.
- No test needs root, the internet or a real box. Scripts run against a
  staged root (`RB_ROOT`) with stand-in commands from `tests/mocks/`; GitHub is
  faked by `tests/fakes/github_server.py`.
- The config file has two readers, in shell and in Python, held to the same
  cases in `tests/config_cases.txt`. Add a new key to both.
- Every shell script passes ShellCheck.

Say in the change what was only tested against stand-ins.

## Installer steps

Each file in `install/lib/` that is a step defines `step_<name>`, honours
`DRY_RUN` (print, change nothing) and returns 0 for no change, 10 for changed,
20 for skipped, or any other code for a failure. Re-running the installer must
be safe.

## Recording decisions

Decisions in force are in [`DECISIONS.md`](DECISIONS.md), and the installer's in
[`install/DECISIONS.md`](install/DECISIONS.md). When a change settles something
future work must respect, add or edit the entry in the same pull request. Edit
or delete an old entry in place: git keeps the history.

[`docs/design.md`](docs/design.md) holds the options weighed for the design's
decisions, numbered D1 onwards. Do not record a new decision there. When a change
makes a statement in it wrong, correct that statement.

## Licence

The project is under [PolyForm Noncommercial 1.0.0](LICENSE), and the owner
may also sell commercial licences. An outside contribution is therefore merged
only after a written agreement with the owner that lets it be licensed both
ways. Ask before you start work on one.

## Security problems

Do not report them in a public issue. See [SECURITY](SECURITY.md).
