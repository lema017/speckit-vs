---
description: "Keep the documentation to what the product does: retire, archive and rewrite what a change left obsolete"
scripts:
  py: scripts/python/capabilities.py
---

# Capability Reconcile

A change can take a feature away, or replace it: the app turns public and the login goes. The catalog, the old spec, the slice map and the docs of the project still describe the login. This step finds what the change left obsolete and cleans it, so the documentation says what is built and nothing that is gone.

It runs after `implement` and after `converge`, once the fold has published the change, and it can be run by hand. It decides on its own and reports at the end. Nothing is committed: every change stays in the working tree, where `git diff` shows it and git undoes it.

## User Input

```text
$ARGUMENTS
```

When the user input names a spec folder, or a record under `specs/_capabilities/_changes/`, that is the change: add `--change <that folder>` to every call below. Otherwise the script uses the feature of this run, and with none it looks at the whole project.

## Limits that always hold

- Never touch code or tests. If something obsolete is still in the code, report it.
- Never delete a spec: archive it with `tidy`.
- Never edit a sealed spec, a `capability-delta.md`, the catalog files or a map by hand. The script writes them.
- Never touch `specs/_product/`. If a screen or an approved rule there is obsolete, report it.
- Write only under `specs/`, `README*.md` at the root and `docs/`.
- Retire a rule only with evidence: the code that was deleted, or the sentence of the change that contradicts it.

## Steps

1. Run `{SCRIPT} reconcile scan` and act on `status`:

   | Status | Exit | What to do |
   |---|---|---|
   | `clean` | 0 | Nothing the script can see is obsolete. Go to step 2 only if the change declares `REMOVED`, or changes or replaces rules of a capability that it did not create. Otherwise say "Reconcile: nothing obsolete." in one line and finish. Read no docs |
   | `found` | 0 | Go on with step 2 |
   | `invalid` | 2 | Report the errors and finish |

   What `found` lists:

   | Field | What it is |
   |---|---|
   | `removed` | Rules the change declared `REMOVED`. `retired: true` means the fold already took them out of the catalog |
   | `code_gone` | Built rules whose every `Code` anchor no longer exists. Each one is a candidate to retire |
   | `specs` | Specs whose every rule is retired. `tidy` archives them |
   | `slices` | Slices nothing will build now. `tidy` marks them `Dropped` |
   | `capabilities` | Capabilities left without rules. `tidy` takes them out of the index |
   | `docs` | `README*.md` at the root and Markdown under `docs/`: where step 5 looks |

2. **Decide which rules to retire.** Read the spec of the change (or the record) and its delta. Then, only for the capabilities the change touches and the ones in `code_gone`, read their `spec.md` under `specs/_capabilities/`. A rule is obsolete when:

   - its code is gone (`code_gone`), and the change did not move it somewhere else. Confirm it: search the code for the behaviour, not only the anchor. A renamed function is not a removal; leave that rule to the fold of a later change.
   - or the change contradicts it, even if its code is still there. Example: "every route requires a session" against "every page is public". Quote the sentence of the change that contradicts it.

   A rule the change only narrows or modifies is not obsolete. When in doubt, keep the rule and report the doubt.

3. **Retire them.** For the rules you decided to retire, write a plan as JSON and pass it with `--plan -` on stdin:

   ```json
   [
     {"rule": "R-login-google-oauth", "observed": "src/auth/google.ts was deleted by specs/014-public-app; nothing calls Google any more.", "replaced_by": "none", "tests": "tests/test_public.py::test_no_login"}
   ]
   ```

   - `observed` says how you know the behaviour is gone: the deleted code, or the quoted contradiction. Never leave it vague.
   - `replaced_by` is the rule of the change that takes its place, or `none`.
   - `tests` is a test that passes because the behaviour is gone (an absence test), or `manual: <how a person checks it>`. With `replaced_by: none` and neither, `check` reports the record as not ready, and you say so in the report.

   Run `{SCRIPT} reconcile record --plan -` and act on `status`:

   | Status | Exit | What to do |
   |---|---|---|
   | `published` | 0 | The rules are retired through `record`, a record under `_changes/` with the history and the evidence. Go on |
   | `invalid` | 2 | Read `step` and `errors`. A bad plan: fix it and run again. A rule that is not in the catalog: drop it from the plan. Anything else: report it and skip to step 5 |
   | `busy` | 5 | Another process is publishing. Run it again once |
   | `recover-needed` | 4 | Run `{SCRIPT} recover`, then start again |

   With nothing to retire, skip this step.

4. **Archive, drop and tidy the index.** Run `{SCRIPT} reconcile tidy --dry-run` first and read what it would do. Then run it without `--dry-run`. Add these when step 2 found them and `tidy` did not:

   - `--archive <spec folder>=<why>` for an old spec that describes only what is gone, such as one with no rules at all. The script refuses a spec that still builds a live rule, and the change itself.
   - `--drop <slice id>=<why>` for a pending slice that would build what is gone.

   What it does: the spec moves to `<feature root>/_archive/<its folder>/` with an `ARCHIVED.md` that says when, which change and why. Each slice gets `- Dropped: <why>`, and the slices that waited for it stop waiting. A capability left without rules leaves the index; its folder stays, with its history.

5. **The docs of the project.** Search the files in `docs` for the terms of the rules that were retired and of the rules the change added or modified: the names of the feature, its screens, its commands. Read only the files where they appear.

   - Remove or rewrite what describes the feature that is gone. Example: the "Sign in" section of the README goes, and "Getting started" no longer says to create an account.
   - Add or update what the change brought, in the same place and at the same depth as the docs already describe things. Do not write a new guide or a new section the docs do not have a place for.
   - Keep the language, the tone and the format of each file. Change only what is about these features.
   - A doc that describes the code, such as an API reference generated from it, is not yours to rewrite: report it.

6. **Report.** One table, one row per thing that changed, each with its reason:

   | What | Where | Why |
   |---|---|---|
   | Rule retired | `R-login-google-oauth` | `src/auth/google.ts` was deleted by specs/014-public-app |
   | Spec archived | `specs/003-login-google` → `specs/_archive/003-login-google` | Every rule it built is retired |
   | Slice dropped | `D-login-reset` in `specs/_slices/login.md` | Every rule it was to build is retired |
   | Capability out of the index | `login` | No rules left |
   | Doc updated | `README.md`, section "Sign in" | It described the login that is gone |

   Then, in a short list: what you kept although it looked obsolete and why, what is still in the code or in `specs/_product/`, and that nothing was committed. End with `{SCRIPT} check` when `record` ran, and report its result in one line.
