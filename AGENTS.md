# AGENTS.md

Keep this file small.

## Workflow

- Edit the working tree only; do not modify the git index (staging area)
  unless the user explicitly asks, including `git add`, `git reset`,
  `git restore --staged`, `git rm --cached`, `git stash`, or any other command
  that writes to the index.
- Do not commit or push unless the user explicitly asks.
- Keep the user informed throughout execution with brief, user-visible
  progress updates. Use your judgment to report meaningful progress, key
  findings, decisions, blockers, and changes in direction. Avoid prolonged
  silent execution, but do not narrate routine actions or interrupt the
  workflow unnecessarily.
- Don't call out that you are following this file; just follow it.

## Code style

- Write code, docs, and comments in the style of the surrounding code. When a
  question is not settled by the codebase, follow the Rust standard library
  conventions.
- Keep comments to a strict minimum. Only comment non-trivial code, or public
  definitions whose arguments are not self-explanatory. Do not remove existing
  comments unless they are directly related to your change.

## Commits

- Follow Conventional Commits with a module scope: `type(scope): summary`.
  Common types: `feat`, `fix`, `perf`, `refactor`, `style`, `docs`, `test`,
  `ci`, `build`.
- Mark public API breaking changes with `!` before the colon.
- If GPG signing is cancelled or times out, retry once. Never skip GPG
  signing unless the user explicitly asks.
- Only create commits when the user asks.

## GitHub

- Use the `gh` command to interact with GitHub, including GitHub Projects.

## Questions

- Options in the `question` tool are read as the user's answer, so mind
  pronoun usage and phrase them in the user's voice.
