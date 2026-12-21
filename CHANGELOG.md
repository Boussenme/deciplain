# Changelog

## Unreleased (development branch, not in a release)

- **Sandbox for model-written code on Windows and macOS.** Code a model wrote now runs on Windows in a new
  AppContainer inside a Job Object for every run, and on macOS in a deny-by-default Seatbelt profile. Before each
  verification, a probe runs in exactly that sandbox and must show that it has no network, cannot read or write your
  files and cannot reach Deciplain's process. If the probe finds anything, nothing runs. Checked so far only on
  GitHub's hosted Windows Server 2025 and macOS 15 machines (*CI* evidence), not yet on a real desktop. Coding
  agents stay unavailable on Windows and macOS. See *Sandboxes* in the reference documentation.
- **Security: system folders are never projects.** On macOS and Windows the folder picker accepted system folders
  such as `/etc` (macOS) or `C:\Windows`; they are now refused, as on Linux.
- **Security: the wake-up socket** of the background service no longer uses a shared `/tmp` path. Like every other
  local socket, it lives in the state folder or, where that path is too long for a socket, in a private per-user
  folder that must be a real, owner-only directory.
- **macOS: data folders reached through a link work.** A state folder under `/var` (a link to `/private/var`) was
  refused as a symlink escape.
- **Updates replace every part of a running copy.** A running server was replaced after an update only when one of
  a few files had changed; it now notices a change to any of Deciplain's Python code.
- **Windows uninstall** also removes any sandbox profile an interrupted run left behind. The installer test now
  updates over a running copy and uninstalls while it runs, and checks that your data is kept.
- **Promoted files keep their exact bytes.** When verified work was copied into your project, text files were
  rewritten with the system's line endings; on Windows a file with Unix line endings then failed the final hash
  check and the change was rolled back. Files are now read and written byte-exact on every system.
- **Database connections close after each use.** A connection used in a `with` block stayed open after an error, so
  Windows could not delete or replace the database file afterwards.
- **Provider requests honour the overall deadline** even before the first response arrives, and a cancelled request
  closes its connection on Windows instead of leaving it half open.
- **Clearer refusals.** A local connection the launcher refuses now gets the reason instead of a broken-pipe error.
- **Measurements.** Each change is now measured on Linux, Windows and macOS for start-up time, memory and response
  times, and the full test suite reports every test on all three systems.

## 0.1.0-rc.2 (release candidate)

First public release, on GitHub. Linux is the release-candidate platform; Windows and macOS builds are experimental.

- **Windows and macOS (experimental).** A per-user Windows installer (no administrator rights) and a macOS app for
  Apple Silicon and Intel, each with its own Python: nothing else to install. Conversation, planning, projects,
  signed permissions and AI providers work. Keys are kept in Windows Credential Manager or the macOS login Keychain.
  Coding agents and AI-written code changes stay unavailable there until a native sandbox passes the same isolation
  checks as bubblewrap on Linux. These builds have passed automated checks on GitHub's hosted Windows and macOS
  machines, not yet real-desktop verification.
- **Platform layer.** Owner-only data folders (protected access lists on Windows), file locks, symlink protection,
  background workers, an owner-only local pairing channel with a peer check (named pipe on Windows), system folder
  dialogs, notifications and browser windows for each system. Data lives in `%LOCALAPPDATA%\Deciplain` on Windows
  and `~/Library/Application Support/Deciplain` on macOS; Linux is unchanged.
- **Credential wording.** The app names the actual keyring (KDE Wallet, GNOME Keyring, Windows Credential Manager,
  macOS Keychain), or "System keyring" in general text.
- **Offline demonstration.** A message the demonstration has no recorded answer for now says that a model must be
  connected, once, instead of failing repeatedly.
- **Clearer states.** A project with no background work shows **Ready** instead of "Not running"; finished work
  shows **Completed · verified**, and a task waiting for you shows **Awaiting your approval**.
- **Demonstration in seven steps.** Your problem, the Guide, the Architect's plan, your approval, work within the
  boundary, verification and the result, each with its recorded evidence one click away. It is still a fixed recording:
  no model, no key, no request to any service.
- **Readability.** The smallest text is now at least 11 px; the welcome and demonstration dialogs fit at 125% and 150%
  display scaling without a second scroll bar. Folder-picker and launcher wording no longer assumes KDE.
- **Diagnostics** no longer fail on a Windows console that cannot show ✓ and ✗.
- **Distribution.** Releases are built and tested by GitHub Actions and published on GitHub Releases with
  `SHA256SUMS.txt`. Documentation website: https://deciplain.boussen.me.

## 0.1.0-rc.1 (release candidate)

Release candidate for internal testing on Linux; not published.

- Two roles, Guide and Architect, each with its own provider and model: popular online providers (OpenRouter,
  OpenAI, Anthropic), any OpenAI- or Anthropic-compatible service, or local models (Ollama, LM Studio, llama.cpp,
  vLLM). Keys are optional where a provider needs none. No usage limits, budgets or spending caps.
- First-run guide with model discovery or manual model IDs, and a clearly labelled offline demonstration.
- Projects run only under signed permissions; coding agents (Codex, Claude Code, Antigravity) work with your own
  accounts inside a bubblewrap sandbox; changes are applied after the project's tests pass in isolation.
- Optional Notion integration with your own token.
- Per-user installer with update, rollback and an uninstaller that keeps your data.
- Sessions end after one hour without activity and after at most eight hours.
- Before a model is connected, project permissions can still be granted and the offline demonstration can run in the
  background; starting live work says that a model must be connected first, and nothing is sent.
