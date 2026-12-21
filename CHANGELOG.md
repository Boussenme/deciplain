# Changelog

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
