# Reopen recognition setup

- **Date:** 2026-12-12
- **Scope:** section 1 installed setup follow-up; API contract 5.9

The first-run notice links to setup only while setup is incomplete. Once models and a recognition
mode are installed, there was no navigation link back to the page. The main navigation now has a
Setup link, allowing the user to inspect the current mode and return to its controls. This does not
change the recognition policy or validate its accuracy.

The navigation regression opens Setup from the library with models installed and Assisted selected,
then checks that the current choice is shown. Installed-shell and keyboard checks remain for the
combined section 1 verification. Optional download progress remains scheduled in section 4.

The focused setup suite passed (15 tests), as did frontend typecheck, lint with warnings denied,
the full test command (267 frontend and four wrapper tests), and the production frontend build.
The first focused command used a path relative to the wrong directory and found no tests; it was
rerun with the workspace-relative path.
