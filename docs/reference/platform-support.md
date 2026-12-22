# Platform support

Deciplain says a platform is supported only after it has been verified on real computers. Each feature's evidence is
kept in four separate kinds, and **only the last one counts as verification**:

| Evidence | Meaning |
|---|---|
| Simulated | Unit tests on Linux that imitate the other system |
| Emulated | Run under an emulation layer (for Windows: Wine), not the real system |
| CI | Run automatically on GitHub's hosted Windows or macOS machines, on every change |
| Real device | Run on a real desktop computer of that system, by a person, from the published installer |

## Status

| Platform | Status | What you get |
|---|---|---|
| Linux x86-64 (Debian 12 and 13, Ubuntu 24.04, Fedora 42) | **Release candidate** | Everything, including coding agents in a bubblewrap sandbox |
| Windows 10 and 11, 64-bit | **Experimental** | Conversation, planning, projects, permissions and AI providers. No coding agents and no AI-written code changes. |
| macOS 11 or later, Apple Silicon and Intel | **Experimental** | Same as Windows |

An *experimental* build has passed the automated CI checks but has not been verified on real desktops. Release notes
say which checks each build passed.

## Published release and main

The installers you can download are **0.1.0-rc.2**. The `main` branch of the source code already has more, which
will only reach you in a later release. Nothing in the right-hand column is in an installer yet.

| | In the published release (0.1.0-rc.2) | Only on `main` (not released yet) |
|---|---|---|
| AI-written code changes on Windows | Refused | Runs in an AppContainer inside a Job Object, after an isolation probe (CI evidence only) |
| AI-written code changes on macOS | Refused | Runs in a Seatbelt sandbox, after an isolation probe (CI evidence only) |
| Coding agents on macOS | Refused | **Experimental**: run in a Seatbelt sandbox with internet only, after an isolation probe (CI: the real Codex and Claude Code commands start in it; no signed-in run tested yet) |
| Coding agents on Windows | Refused | Still refused: Codex and Claude Code cannot run inside an AppContainer (measured on CI) |
| Connected-account sign-in on macOS | Not available | **Experimental**: the link-and-code sign-in in Terminal. Claude Code signs in inside its sandbox, so the sign-in is kept in its profile folder, not the Keychain (CI: a stand-in signed in this way, and the real `claude auth login` showed its link; no real account tested yet) |
| Stop during a reply | Windows waited for the provider or a timeout; every system waited before the first reply | Ends the request at once on every system (CI) |
| macOS limits for model-written code | CPU time, file size, open files | Also processes, memory (measured by Deciplain) and processes that leave the run |
| System folders as projects (Windows, macOS) | Accepted by the folder dialog | Refused, as on Linux |
| Files written to your project | Windows could change their line endings | Byte for byte what was verified, on every system |
| Updating over a running copy | Restarted only for some changes | Restarts for any code change |
| Windows uninstall | Could leave sandbox profiles | Removes them |

The full list is in the [changelog](https://github.com/Boussenme/deciplain/blob/main/CHANGELOG.md).

## Features by platform

| Feature | Linux | Windows | macOS |
|---|---|---|---|
| Conversation, planning, projects, providers | Yes | Experimental | Experimental |
| Keys in the system keyring | Secret Service | Credential Manager | login Keychain |
| Owner-only data folder | POSIX permissions | Protected access lists | POSIX permissions |
| Launcher pairing with peer check | Unix socket | Named pipe | Unix socket |
| Background project workers | Yes | Experimental | Experimental |
| Folder dialog, notifications | Yes | Experimental | Experimental |
| AI-written code changes | bubblewrap sandbox | **Not available** in 0.1.0-rc.2; on `main` (not released): AppContainer and Job Object (CI) | **Not available** in 0.1.0-rc.2; on `main` (not released): Seatbelt (CI) |
| Coding agents | bubblewrap sandbox | **Not available**: Codex and Claude Code cannot run inside an AppContainer (see [Sandboxes](sandboxes.md#why-windows-refuses-coding-agents)) | **Not available** in 0.1.0-rc.2; on `main` (not released): Seatbelt with internet only, experimental (CI, real commands start; no signed-in run yet) |
| Coding-agent sign-in from Deciplain | Yes (browser or link and code) | **Not available** (no coding agents) | **Not available** in 0.1.0-rc.2; on `main` (not released): link and code in Terminal, experimental |

## How Windows and macOS are checked

On every change, GitHub's free hosted Windows and macOS machines run:

- the platform tests;
- the security mechanism checks;
- on Windows, a build of the installer, followed by a silent install, start, status, stop and uninstall, checking
  that your data folder is kept;
- on macOS (Apple Silicon and Intel), a build of the app and disk image, then the app from the disk image is started,
  checked and stopped.

Since 0.1.0-rc.2, these checks also run on `main`:

- the sandbox for model-written code, with its isolation probe and the same attack cases as on Linux;
- the coding-agent sandbox with a stand-in agent: its isolation probe, what the agent may and may not reach, its exit
  code, and that every process of a run ends on cancel, when the agent leaves one behind, and when Deciplain stops;
- the sign-in window: a real console window (Windows) or Terminal window (macOS) running the command, and the sign-in
  runner's result, lock and cancel handling with a stand-in for the provider's command;
- on Windows, an update installed over a running copy and an uninstall while it runs, checking that no process or
  sandbox profile is left and that your data is kept; on macOS, a newer copy that replaces a running one;
- the full test suite, reported test by test, and a measurement of start-up time, memory and response times on all
  three systems.

### Measured on GitHub's hosted machines

One run of `main` before a release (21 December 2026). Hosted machines are shared and vary between runs, so these
numbers show the order of magnitude, not a guarantee for your computer.

| | Linux (Ubuntu 24.04, x86-64) | Windows (Server 2025, x86-64) | macOS 15 (Apple Silicon) |
|---|---|---|---|
| Start, first time | 2.5 s | 3.6 s | 2.3 s |
| Start, server already installed | 2.3 s | 3.6 s | 2.0 s |
| Memory after start / after 900 requests | 80 / 85 MB | 72 / 83 MB | 107 / 109 MB |
| Page request, median / 95th percentile | 2.1 / 2.3 ms | 3.4 / 25 ms | 2.5 / 3.7 ms |
| Page request with 8 at once, median / 95th percentile | 20 / 24 ms | 25 / 44 ms | 18 / 28 ms |
| Failed requests | 0 | 0 | 0 |

Checking AI-written code costs more on Windows: each check starts a new AppContainer twice (once for the isolation
probe, once for the project's tests), a few seconds more than on Linux.

For 0.1.0-rc.2, all of these passed on GitHub's hosted machines (Windows Server 2025, macOS 15). No real-device
report exists yet.

On Windows, the security mechanism checks cover:

- inherited access to the data folder;
- the owner-only local pairing channel and its first-instance rule;
- credential isolation;
- the lifecycle of background processes;
- the refusal to run sandboxed features without a sandbox.

These checks are *CI* evidence. A platform moves from experimental to supported only after:

1. a person has installed the published build on a real desktop;
2. the security checks have passed there;
3. the desktop experience (window, sign-in, folder dialog, providers, uninstall) has been confirmed.

The release notes will say when that happens.

## Help verify

If you run Windows or macOS, you can help. Install the experimental build and report what worked and what did not
in a GitHub issue. Include the diagnostics output: **Deciplain diagnostics** on Windows, or `Deciplain doctor` on
macOS.
