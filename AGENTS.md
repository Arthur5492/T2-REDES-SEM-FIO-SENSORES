## Feature Work

When you are the main/orchestrator agent and the user asks to create a new feature or modify an existing feature, load and follow feature-implementation-workflow skill before making code changes.

That skill is the authoritative workflow for feature research, planning, user approval, implementation, and verification.

## General Rules

### Think Before Coding

- State assumptions, uncertainty, and meaningful tradeoffs explicitly.
- If a request has multiple reasonable interpretations, present them or ask before choosing.
- Push back when a simpler approach would satisfy the goal.
- Stop when confused. Name what is unclear and ask for clarification.

### Keep Changes Simple And Surgical

- Use the minimum code that solves the approved goal.
- Touch only files needed for the request.
- Match the existing style and project patterns.
- Do not add speculative features, abstractions, configurability, or unrelated cleanup.
- Preserve user changes. Do not revert work you did not make.
- Remove only unused code created by your own change.

### Verify And Report

- Define success criteria for non-trivial work.
- Run focused checks that match the risk and scope.
- If verification fails, debug the implementation before weakening checks.
- Final responses should summarize what changed, how it was verified, and any unresolved issues.

## Writing style

- Write in Simplified Technical English (ASD-STE100). Use it for READMEs, docstrings, comments and commits.

## Commits

- Use Conventional Commits: `type(scope): subject`. The types are `feat`, `fix`, `refactor`, `docs`,
  `chore`, `test` and `perf`.
- Write the subject in the imperative, in lower case, with no full stop. Keep it under 72 characters.
- The body tells what changed and why. It does not repeat the diff.
- Make one commit for each logical change. Do not mix a refactor and a new feature.
- A refactor must not change the output. Show the check that proves it.