# haikode completion and verification matrix

Last updated: 2026-12-29. This file records executable evidence, not
intended behavior. Every PASS below names the machine class it was
demonstrated on; nothing is claimed from reading the source alone.

Hardware the evidence comes from: a stock-named x86_64 desktop
(hrev57937), a 32-bit x86_gcc2 Acer Aspire One (R1/beta6, hrev59866), and
a MacBook5,1 (R1/beta6 development, hrev59917) run by an independent
reviewer.

## Release boundary

- v0.1.6 native runtime fix, source `73bffd4ccc56e85f0a4e90e45e6b7034e38a7c17`:
  the reported desktop "store busy" failure was reproduced on physical
  x86_64 as `python3: command not found`. The installed v0.1.5 native binary
  contained that hardcoded command, while only `python3.10` was available.
  The fix shares one probed launcher for config/history and conversation
  workers, removes implicit developer-tree shadowing, reports actual list
  errors without endless retries, and makes error placeholders non-selectable.
  Session listing no longer reads provider configuration.
  The final local baseline ran 2551 tests with only the four known failures
  and five platform skips. Physical x86_64 ran all 2551 with no skips/errors
  and only those four failures; all 13 fixtures and the performance audit
  passed. The native ConfigBridge probe compiled and executed output, stdin,
  failure-status and real isolated session-list paths without a GUI or access
  to the user's session store. The `0.1.6-152` x86_64 package passed source-byte,
  metadata, native-version, ELF, resource, link and clean-content checks.
  SHA-256: `d145806857836f4a19dcb5803c9792a5b495330fea77834362e98bcfba4854c2`.
  Physical x86_gcc2 passed the same 2551-test baseline (four expected failures,
  two platform skips, no errors), all 13 fixtures, deterministic performance
  audit, native bridge probe and package checks. Its matching `0.1.6-152`
  artifact has SHA-256
  `3dc2033827aec1c64a7aca9d2472d77bbadea3c76279264d866a03f259918ca0`.
  Both native binaries contain the shared runtime resolver and no longer
  contain the diagnosed hardcoded configtool launch command. No installed
  package, live user database or desktop window was changed during QA.
  Operator desktop/upgrade acceptance remains **TO VERIFY**.
- v0.1.5 candidate: resume-picker implementation `2413d30` passed the full
  baseline on physical x86_64 Haiku with Python 3.10 and only the four known
  wiring failures. All fixture validations and the deterministic performance
  audit passed there. A physical-Haiku PTY probe showed `--resume` opening the
  session list and Enter restoring the saved transcript, model and plan agent;
  both probe processes were reaped. This used an isolated checkout, temporary
  session stores and a scripted provider. The versioned candidate `0e6eda0`
  also passed all 19 resume regressions and the native-version consistency
  check on that machine, then built `haikode-0.1.5-146-x86_64.hpkg`.
  Package metadata, ELF architecture, Python source bytes, native version
  0.1.5, signature, icon attributes, launch links, documentation and clean
  contents passed inspection. The copied artifact matched SHA-256
  `aa0da51baf489859bf156a1d756a41c36fc8e2c6eaa7bad2af9d19eb65373cd2`.
  On 2026-09-06, the same versioned commit passed the 2541-test baseline on
  physical x86_gcc2 (four expected wiring failures, two skips, no errors), all
  13 fixtures, the deterministic performance audit and both reaped PTY probes.
  Its native build and the same extracted-package checks passed for
  `haikode-0.1.5-146-x86_gcc2.hpkg`, SHA-256
  `ecfc63c203861b903d30abb183df5c6f699c166bcc6e0ec29539150880c1e17b`.
  Published [v0.1.5](https://github.com/big-hill/haikode/releases/tag/v0.1.5)
  from `0e6eda0ed568ae17d3a695af0c7a6912ecb848a5` with both packages and
  SHA256SUMS. Fresh GitHub downloads matched both native artifacts and GitHub
  asset digests; the latest-release endpoint selected v0.1.5. The installed
  x86_gcc2 v0.1.4 updater imported from `/boot/system` selected the matching
  v0.1.5 asset, downloaded and verified its digest and HPKG identity, then
  removed its temporary download without installing. Publication was
  explicitly requested to enable the operator's update test. Installed-package
  `/update`, close/reopen, persistent-state preservation and a real prompt
  remain **TO VERIFY**; no package installation or native GUI launch was
  performed in this acceptance run.
- Published `v0.1.0` at `0016d1c` completed the dual-architecture release gate:
  x86_64 and x86_gcc2 packages, native suites, fixture validation, package
  inspection, and an independent x86_64 HaikuDepot install.
- Published `v0.1.1` at `8fe7009` has matching `0.1.1-109` x86_64 and
  x86_gcc2 packages. The 2440-test baseline, all 13 fixture validations,
  deterministic performance audit, native build, package metadata, signature,
  multiple-launch flag, HVIF icon, links, documentation and clean package
  contents were checked on both physical architectures. A manual `/update`
  from v0.1.0 found v0.1.1, downloaded the matching x86_64 asset, and printed
  the correct installation path. Package activation, state preservation and
  the post-upgrade prompt remain **TO VERIFY**.
- Published `v0.1.2` at `374bada` has matching `0.1.2-119` x86_64 and
  x86_gcc2 packages. The 2460-test baseline, all 13 fixture validations,
  deterministic performance audit, native build, package metadata, signature,
  multiple-launch flag, app version 0.1.2, 2728-byte HVIF icon, links and clean
  contents passed on both physical architectures. GitHub reports SHA-256
  `575826452d8e80abd61b3fa8ffbed47dbb8ebc500c74acfc257966b4da587697`
  for x86_64 and
  `be6c276c150c65e6f7e91f72ada6fa4254c66baf0b15a5e835e3acc41ebf3fa7`
  for x86_gcc2; fresh post-upload downloads matched the local packages byte
  for byte. The live latest-release check from installed x86_64 `0.1.1-118`
  selected v0.1.2, its matching asset and digest. The user-driven `/update`,
  close/reopen, state-preservation check and real prompt remain **TO VERIFY**.
- Candidate `76910f0` makes an explicit `/update` verify GitHub's asset digest
  and HPKG name/version, then wait for `pkgman install -y` to complete. Its
  2455-test baseline passed on macOS and physical x86_64 Haiku with only the
  four documented wiring failures; the native app also built there. The final
  candidate downloaded the live GitHub asset, verified it as `haikode
  0.1.1-109`, and cleaned its private temporary copy on x86_64 without
  installation. The full branch at `192c8cd` was then built as
  `haikode-0.1.1-114-x86_64.hpkg` and upgraded the physical system from
  `0.1.0-106`. A fresh process imported the new packaged updater, while the
  configuration and session database hashes remained unchanged. User-driven
  close/reopen plus a real prompt remain **TO VERIFY**. The same updater at
  branch tip `393efe5` then passed the 2455-test baseline, all 13 fixture
  validations and the deterministic performance audit on physical x86_gcc2.
  Its native package built as `haikode-0.1.1-115-x86_gcc2.hpkg` (SHA-256
  `a00f928c2407b0042fd9e10a2fd25574f2cda9506427f04d58eeea6a3ca57a92`);
  metadata, clean contents, 32-bit binaries, app signature and updater code
  were inspected. The live release path also selected, verified, parsed and
  cleaned the published x86_gcc2 asset without installing it.
- Candidate `8aa2da9` restores normal Haiku Terminal wheel scrolling after a
  completed turn without stealing single-arrow prompt history. Exact raw-PTY
  wheel-burst and single-arrow tests passed on physical x86_64 and x86_gcc2
  Haiku. The 2459-test baseline also passed on macOS and physical x86_64 with
  exactly the four documented wiring failures and no others.
- Candidate `d96a902` (session store out of WAL on Haiku, ADR
  `20260816-0312`, plus picker error surfacing, `browse()` fast reads, and
  `-shm`-only recovery). The 2486-test baseline passed on macOS with exactly
  the four documented wiring failures. On physical x86_64 Haiku:
  store/TUI/turn suites pass on the machine; the user's real 23 MB store
  (36 sessions, 8894 messages) converted out of WAL on first open in 0.08 s
  with `integrity_check` ok, counts unchanged, and a kept `.pre-rollback`
  snapshot; three simultaneous CLI processes then listed sessions with no
  `locking protocol`; and the operator ran two live TUI instances
  side-by-side on the physical display with real prompts on 2026-08-17 —
  the original two-instance failure did not reproduce. Measured basis: one
  resident writer plus a repeated opener over 12 s completed 5 opens under
  WAL against ~159 under a rollback journal; three writers plus three
  readers under DELETE sustained p50 0.013 s commits and p50 0.001 s picker
  reads. Recovery of the wedged store also demonstrated Haiku keeping a dead
  process's byte-range locks (`SHARED` range HELD on the live file, free on
  a byte-identical copy) — recorded in the ADR as an expected
  conversion-refused case until reboot.
- Published `v0.1.3` at `d3d789b` has matching `0.1.3-132` x86_64 and
  x86_gcc2 packages, both built from that commit. The 2486-test baseline,
  all 13 fixture validations, deterministic performance audit, native build,
  package metadata, version and clean contents passed on both physical
  architectures (one pty flake, `test_keys_are_delivered`, passed 3/3 in
  isolation and in a clean full rerun on x86_64). GitHub reports SHA-256
  `1e36987e8c30bd1ec1a51b2d46b1e2e5e44ff99fb349f25ac702dfbe68c28e91`
  for x86_64 and
  `94c0a649944895da3fb6a4016ffb9fb8ab1fa32f62a5ad3cb5c76ccba7a6b1fe`
  for x86_gcc2; fresh post-upload downloads matched the local packages byte
  for byte. **The operator then completed the full user-driven upgrade on
  physical x86_64 on 2026-08-18: `/update` inside installed `0.1.2-119`
  found v0.1.3, verified the digest, installed via pkgman, and after one
  close/reopen the upgraded haikode ran with sessions preserved and a real
  prompt.** This closes the activation-flow item left open since v0.1.1.
- Candidate (post-v0.1.3): the session database and every file it feeds —
  backups, the pre-rollback snapshot, the guard — are now written 0600, the
  mode config.json has always had, and an existing store is tightened on
  first open. Verified on physical x86_64: the 96-test store suite passes on
  the machine, and one open of the field store flipped it and its rotated
  backup from 0644 to 0600 in place.
- MCP interop against a third-party server: haikode's `RemoteMCPClient`
  connected to Pippo (`codeberg.org/atomozero/Pippo`, native Haiku MCP
  server, JSON-RPC over `127.0.0.1:2607`) with zero code changes — `/mcp`
  reports `pippo connected (38 tools)`, four SAFE tools (`system_info`,
  `list_windows`, `query_fs`, `haiku_docs`) returned real results through
  `MCPProxyTool`, and the operator completed a live model turn using Pippo
  tools with the `mcp` permission flow on 2026-08-17.
- Published `v0.1.4` at `9a46b58` has matching `0.1.4-142` x86_64 and
  x86_gcc2 packages, both built from that commit. The 2521-test baseline,
  all 13 fixture validations, deterministic performance audit, native build,
  package metadata, version and clean contents passed on both physical
  architectures. GitHub reports SHA-256
  `09616413baa1f84850415c341164859b47bbdfb47689824d1507a66c7bb299e7`
  for x86_64 and
  `0094d4f2135d21e146f0a54513a2435ab7fcb776d8fb648bbb40be32b03e6373`
  for x86_gcc2; fresh post-upload downloads matched the local packages byte
  for byte. Unlike earlier releases the x86_64 package was installed with
  `pkgman` and used by the operator *before* the tag: 58 sessions and 11119
  messages survived the upgrade with the store still in `delete` mode, and
  `/effort` and `/mcp` answered from the installed build.
- Reasoning-effort levels for the OpenAI-compatible transport were measured
  against the live endpoints on 2026-08-18 and corrected on 2026-08-22:
  grok-4.6/4.5 accept `minimal/low/medium/high/xhigh`, grok-4.3 also `none`,
  grok-4.20 rejects the parameter, and Ollama accepts
  `none/low/medium/high/max`. `xhigh` was missing from the first table
  because the probe that built it never asked for that value -- the
  maintainer caught it against xAI's documentation before release. A guard
  test now requires every level named in the module to appear in some
  endpoint's tuple.
- Candidate (post-v0.1.3): tool-result images reach the model's eyes. On
  physical x86_64 with the operator's live store and two TUI instances
  already running, a one-shot `mcp_pippo_screenshot` turn on a vision model
  returned a description naming the actual window titles, the Deskbar clock
  and the desktop icons on screen — the image travelled MCP -> neutral Msg
  -> Responses API as a labelled user part. Pippo wraps its screenshot as
  JSON inside a text part rather than the spec's image part; the shim that
  unwraps it also keeps 600 kB of base64 out of the prose. 315 tests across
  the store, provider and MCP suites pass on the machine; the additive
  `images` column migrated the live store in place.

Recorded release evidence is a snapshot. Git, current test output, package
metadata, and observed target behavior override it when they differ.

| Requirement | Current evidence | Status |
|---|---|---|
| Standalone CLI on Haiku | Installed and used daily on all three machines; no Node, Bun, tunnel or external server. Deployment is git push to a bare repo on the box. | PASS |
| Curses TUI + REPL engine | Driven end-to-end through a real pty on Haiku (`tests/render_tui.py`); slash commands, dialogs, queueing, steering, farewell flow and after-turn wheel scrolling are covered. Exact raw-PTY wheel-burst and single-arrow checks passed on physical x86_64 and x86_gcc2 Haiku. | PASS |
| Provider protocols | ChatGPT device OAuth + Responses SSE, SuperGrok RFC 8628 + bearer chat, OpenAI-compatible SSE, Gemini dialect, keyless zen. Real device logins completed in the field; live sessions run daily on subscription accounts. | PASS |
| Secrets | BKeyStore helper (`hai-keystore`), hidden input, mode-0600 fallback, redaction layer with its own canary tests. | PASS |
| Sessions, undo, compaction | SQLite store with file snapshots; automatic compaction keeps the raw transcript and checkpoints its latched provider view across desktop workers; `/compact undo` restores a manual fold. WAL guard incidents and checkpoint reuse have regression tests. On Haiku the store leaves WAL (ADR `20260816-0312`); concurrent multi-process access was verified on the physical machine, including a live two-TUI session by the operator. | PASS |
| HPKG packaging | Published v0.1.2 packages were built on physical x86_gcc2 and x86_64 from commit `374bada`; architecture, version `0.1.2-119`, contents, BFS resources, checksums and fresh post-upload bytes were verified on both. Candidate `0.1.1-114` previously completed an in-place physical x86_64 upgrade with persistent-state hashes unchanged. | PASS structural and published bytes on both architectures; TO VERIFY v0.1.2 activation |
| Real Haiku release gate | v0.1.2 passed the 2460-test baseline, all 13 fixture validations, deterministic performance audit, native build and exact raw-PTY wheel/history checks on x86_gcc2 and x86_64. The installed x86_64 updater selects the live release's correct asset and digest. User-driven `/update`, restart and a simple real prompt remain to verify. | PASS automated/structural/download selection; TO VERIFY user-driven activation |
| MCP + LSP | Configured MCP servers join the tool set behind the `mcp` permission key; `ctx.lsp` provides diagnostics after edit/write. Covered by the suite; exercised with local servers and, on physical Haiku, against the third-party Pippo server (38 tools) end to end including a live model turn. | PASS |
| Skills | `SKILL.md` discovery (global + project), catalogue in the system prompt, on-demand loading via the `skill` tool, `/skills` report. Worked example ships in `docs/examples/skills/`. | PASS |
| Subagents, cross-provider | Agent definitions and per-call `model` may pin any configured provider's model; the sub-agent runs on its own client or fails loudly. | PASS |
| Native desktop app | Builds, installs and runs its worker on Haiku. Multiple simultaneous windows, independent model selection, visible window cascading and continuous reasoning text were exercised on the physical x86_64 machine. Convergence on the full TUI feature set is tracked, not claimed. | PARTIAL |

## Automated checks

```sh
HAI_DISABLE_KEYSTORE=1 python3 scripts/ci_baseline.py
```

On 2026-12-29 the parallel worker changes passed the Python 3.14 baseline
on Linux with five platform skips. Physical Haiku x86_64 and x86_gcc2
each ran 421 focused tests under Python 3.14 and 3.10. Only the hard-link
test was skipped on each run. The tests include forced process exit
between a worker write and batch completion, followed by session recovery
and byte-for-byte undo.

A live ChatGPT Ultra turn on each architecture used three overlapping
`gpt-6.3-astra` sessions at `max`. Two writers updated a CRLF file and
created a second file. A third worker read a control value. A test policy
verified the two diff requests and worker labels. Session undo restored
the original bytes and removed the new file. Other transports were tested
with scripted responses. Visible desktop acceptance remains open.

On 2026-12-28 the ChatGPT catalogue changes brought the suite to **2613
tests**. Linux with Python 3.14 passed with five platform skips. Physical
Haiku x86_64 passed all tests on both Python 3.14 and 3.10. On x86_gcc2
the Python 3.10 run skipped two ripgrep tests. Both architectures passed
the 82 targeted provider, model and desktop bridge tests on both versions.

Local Python 3.14 packages upgraded from revision 155 to 156 on both
architectures. All 92 installed files and links matched each extracted
package. The compiled ConfigBridge listed five fixed efforts for
`gpt-6.3-astra`. On both machines a live ChatGPT response confirmed the
requested model and `max` effort. Sending `ultra` directly returned HTTP
400 despite its presence in the catalogue. Revision 156 excluded that client mode
from its selector. These checks did not exercise a visible desktop window.

On 2026-12-28, physical Haiku R1~beta6 hrev59866+101 on x86_gcc2 ran
**2607 tests** on each of Python 3.14.11 and 3.10.22. Both runs passed
2605 tests and skipped two that require ripgrep. Both skipped tests passed
separately on both interpreters with an isolated HaikuPorts ripgrep 14.0.1.
The initial setup had placed the test store in the default settings path
under a disposable home. The isolation guard caught this. Each full rerun
used a separate test store, with no test changes. Both interpreters passed
13 fixture checks, completed the performance audit and opened the palette
in default, light and monochrome PTYs.

The installed x86_gcc2 package 0.1.4-142 launched the system Python 3.14
with its module installed only for 3.10. Explicit Python 3.10 ran
`doctor`. A local 0.1.6-155 build produced both native binaries and an
x86_gcc2 HPKG targeting Python 3.14. All 83 packaged source files matched.
Both launchers ran `doctor` and opened the palette from the extracted
package in an isolated environment. A loopback provider exercised resume,
archive, restore, fork, token counts and a desktop worker turn. The native
bridge listed both sessions. Package activation, GUI interaction, keyring
access and a live provider were outside this run.

On 2026-12-28 a subsequent `pkgman` upgrade from 0.1.4-142 to 0.1.6-155
on physical x86_gcc2 restored both CLI launchers. All 92 active files and
links matched the HPKG, including the app signature, flags and icon. With
temporary ripgrep 14.0.1 on PATH, the installed Python 3.14.11 engine
passed **2607 tests** with no skips. All 53 loaded haikode modules came
from the system package. In three isolated PTYs the first screen text
appeared after 6.10–6.12 seconds. An initial check sent Ctrl+P too early
at 4.5 seconds. After startup the palette opened in all three themes.
The installed launchers and desktop worker completed the loopback session
checks. The native bridge listed existing sessions from an isolated copy
that passed SQLite's quick check. Settings, OAuth data and history retained
their checksums and permissions. Physical GUI and live authentication
remain unverified.

On 2026-12-28, the two remaining wiring checks failed before the changes
and passed afterwards with the audit file unchanged. All six new regression
tests failed against the original main branch and passed in the working tree.
The **2607-test** suite ran without failures or errors on Linux (Python 3.14,
five skips) and physical Haiku x86_64 (Python 3.14.11 and 3.10.22, no skips).
Both Haiku runs passed all 13 fixture checks and completed the performance
audit. CI now requires a passing suite with no wiring exemptions.

On both Haiku interpreters, isolated PTY runs opened the command palette
with Ctrl+P and checked paging and terminal colour sequences for default,
light and monochrome themes. Switching from mono to light with `/reload`
worked in a running session. Scripted replies with split and missing usage
kept separate counts. A fork after compaction preserved counts across
renumbered messages. These checks used the source tree over SSH. They did
not replace the installed package or assess the physical display.

A subsequent local HPKG build on 2026-12-28 upgraded x86_64 from 0.1.6-154
to 0.1.6-155 through `pkgman`. All 83 packaged source files matched the build
tree. All 92 active files and links matched the extracted payload, including
the application signature, flags and icon. The installed Python 3.14.11
engine passed **2607 tests** without skips. Both CLI names ran `doctor`
and opened the command palette in a PTY. A loopback provider served two
CLI turns across a resume and a desktop worker turn. The native bridge
listed both sessions. Restore and fork preserved the reported reply counts.
An isolated history copy passed SQLite's quick check and opened through the
bridge. Original settings, authentication files and history retained their
checksums and permissions. GUI interaction and live credentials were not tested.

The earlier 2026-12-28 Python runtime change passed the **2601-test** baseline on
physical Haiku x86_64 with Python 3.14.11 and 3.10.22. Each run had the
two expected wiring failures, no skips and no errors. Both passed all 13
fixture validations and the performance audit. Linux with Python 3.14
had the same two failures and five platform skips.

The default HPKG selected 3.14 with both interpreters present. A second
build explicitly targeted 3.10. For each, the dependency, vendor path,
launcher, application signature, alias and 83 source files matched the
target. Each package was extracted into a separate temporary Python
environment. Both CLI names ran `doctor` and opened the palette in a PTY.
The desktop runtime launched the session list and a scripted worker on
both versions. A temporary SQLite session retained all three messages
across writes from 3.10, 3.14 and 3.10 in sequence.

On 2026-12-28 a local x86_64 build upgraded the installed 0.1.6-152 to
0.1.6-154 through `pkgman`. All 92 active files and links matched the
extracted HPKG. Both CLI names ran `doctor` and opened the installed TUI
on Python 3.14.11. With the system module loaded, all 554 focused tests
passed and the full 2601-test baseline reported only the two known failures.
The native config bridge listed sessions from an
isolated copy of the existing database. A loopback test provider served
two CLI turns across a resume and one desktop worker turn. The native
bridge listed both new test sessions. The checksums and permissions of
the original settings and history files stayed unchanged. Interactive
desktop acceptance, live authentication and x86_gcc2 testing remain open.

The 2026-12-28 Linux run for the TUI command palette passed the baseline
on Python 3.10 and 3.14 with **2594 tests**, five skips and two expected
failures on each.
Only the unused public function inventory and the project theme failed.
Both `PaletteDefaultCommandSetIsUsed` checks passed unchanged. The 537
focused turn, TUI, palette, keybinding and palette audit tests passed on
Python 3.10 through 3.14.

Local PTY checks with `tests/render_tui.py` covered filtering, Unicode
titles, two buffered Esc presses, draft preservation, reports, masked key
entry, logout cancellation and provider selection with isolated test data.
Simulated providers verified that a pending turn stays in its original
session and device sign-in preserves the conversation. A delayed compact
command left the screen responsive and preserved draft input. After resume,
undo removed the last of three text-only turns and preserved the preceding
edit. The previous version read all eight messages of a test session.
When it appended an unmarked turn, the new version refused an ambiguous
undo and retained all ten messages. In 20 Linux PTY trials with a synthetic
permission request, queued paste input caused 20 unintended approvals
before the input guard and zero afterwards. This covers one timing pattern.

On 2026-12-28 the same source passed the baseline on physical Haiku
x86_64 with Python 3.10.22 and 3.14.11. Each ran **2594 tests** with
the same two expected failures, no skips and no errors. All 537 focused
tests passed on each interpreter. Both ran the performance audit and
Python 3.10 validated all 13 benchmark fixtures.

On each interpreter, 17 isolated curses PTY checks passed, including
search, draft preservation, Unicode rename, masked key entry, logout and
provider selection. Queued input caused no approvals in 20 synthetic
permission trials per interpreter. With a scripted provider and real
SQLite storage, a pending response stayed in the original session.
After resume, four undo actions removed one turn each and only the last
restored the edited file.

The installed 0.1.6-152 CLI failed separately. Its launcher selected
Python 3.14 while the packaged module was under Python 3.10.
`python3.10 -m haikode doctor` succeeded outside the source tree.

After the HPKG launcher fix, the 2026-12-28 baseline ran **2597 tests**
on Linux (Python 3.14, five skips) and physical Haiku x86_64 (Python
3.10.22 and 3.14.11, no skips). Only the two known audit failures
remained. The three new launcher tests cover runtime selection, argument
and exit status forwarding, explicit checkouts and a missing dependency.
On Haiku the freshly built HPKG contained the expected launcher, Python
sources, `cmd:python3.10` dependency and `hai` link. Both extracted commands
ran `doctor` and opened the palette in a PTY against the installed module
and, with `HAIKODE_HOME`, the extracted module. A local shadow module and
inherited `PYTHONPATH` did not override the default. The package was not
activated. Testing this launcher on x86_gcc2 remains open.

Interactive Haiku Terminal, device sign-in and native keystore acceptance
remain open. Use isolated sessions and test credentials. Check each area
separately, then repeat the combined flow.

1. In Terminal, search for `session`, `provider` and unavailable `undo`.
   Verify the selected action before Enter. Cancel Rename with two quick
   Esc presses and paste two lines into it. Neither should send the draft.
2. Trigger a harmless permission request during search and during a paste
   at the prompt. Require an explicit answer after the choices appear.
   Start a new session and verify that temporary grants are gone.
3. Try switching sessions during a response. Confirm both messages stay
   in the original session. Resume after a file edit and three text turns.
   Each undo must remove one turn. Only the fourth may restore the file.
4. Test device sign-in cancellation before approval, successful sign-in
   and logout with the native keystore. Confirm the active client and
   the next request reflect the expected account and retain the history.

The 2026-08-18 Mac run executed **2521 tests** with four known wiring
failures and four skips.

The physical x86_64 and x86_gcc2 v0.1.2 release runs each discovered **2460
tests** and passed `scripts/ci_baseline.py`: exactly the same four intentional
wiring failures, platform-appropriate skips, no other failures and no errors.
Both also passed all 13 fixture validations, the deterministic performance
audit and exact raw-PTY wheel-burst versus single-arrow checks.

The physical x86_64 scroll-candidate run also executed **2459 tests** with the
same four intentional failures, four skips, no other failures and no errors.
Its exact raw-PTY checks distinguish a three-arrow wheel burst from a single
prompt-history arrow. The same targeted 25-test regression set and exact PTY
checks passed on physical x86_gcc2.

The physical x86_gcc2 updater-candidate run also executed **2455 tests** with
the same four intentional failures, two platform-specific skips, no other
failures and no errors.

The no-network performance probes are also executable evidence:

```sh
HAI_DISABLE_KEYSTORE=1 python3 benchmarks/performance_audit.py --pretty
```

They cover provider-round counts, time to first SSE event, retry attempt ids,
compaction reuse, cross-process checkpoint restoration, SQLite writes/backups,
MCP startup budget and desktop worker startup. They intentionally do not claim
live-provider or TLS latency.

## Acceptance shape

Completed v0.1.0 acceptance runs used one SSH connection per machine and left
no processes behind (`ps` verified). The independent review on hrev59917 also
rebuilt the package, compared installed trees against the checkout by hash,
and audited the full git history for personal identifiers (zero findings).
For v0.1.1, GitHub's downloaded release assets matched the locally verified
packages byte for byte, and the live `releases/latest` response selected the
correct asset for both architectures. The equivalent updater candidate was
activated on x86_64 with unchanged persistent-state hashes, but that does not
replace the pending user-driven close/reopen and real-prompt checks against an
installed release asset.

For v0.1.2, the release tag resolves to the exact dual-architecture build
commit, GitHub's asset digests match `SHA256SUMS.txt`, fresh downloads match the
locally inspected packages byte for byte, and the installed x86_64 updater
selects the correct live asset. Activation remains a separate user-observed
test.
