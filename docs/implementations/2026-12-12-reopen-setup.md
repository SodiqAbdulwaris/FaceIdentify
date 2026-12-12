# Reopen recognition setup

- **Date:** 2026-12-12
- **Scope:** section 1 installed setup follow-up; API contract 5.9

The first-run notice links to setup only while setup is incomplete. Once models and a recognition
mode are installed, there was no navigation link back to the page. The main navigation now has a
Setup link, allowing the user to inspect the current mode and return to its controls. This does not
change the recognition policy or validate its accuracy. The form initially selects the saved mode,
or Assisted when no choice has been made, and preserves a user's selection during refetches.

The navigation regression opens Setup from the library with models installed and Assisted selected,
then checks that the current choice is shown. Another test checks a saved Automatic mode is selected
and can be changed to Assisted. An independent review identified the previous contradictory default;
the form was corrected. Installed-shell and keyboard checks remain for the
combined section 1 verification. Optional download progress remains scheduled in section 4.

The focused setup suite passed (16 tests), as did frontend typecheck, lint with warnings denied,
the full test command (268 frontend and four wrapper tests), and the production frontend build.
The first focused command used a path relative to the wrong directory and found no tests; it was
rerun with the workspace-relative path.
