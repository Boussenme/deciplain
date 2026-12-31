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
| Windows 10 and 11, 64-bit | **Experimental** | Conversation, planning, projects, permissions, AI providers, and AI-written code changes in a native sandbox. No coding agents. |
| macOS 11 or later, Apple Silicon and Intel | **Experimental** | Same as Windows, plus coding agents as an experiment (no signed-in run tested yet) |

An *experimental* build has passed the automated CI checks but has not been verified on real desktops. Release notes
say which checks each build passed.

## Known limitations in 0.1.0-rc.11

**Windows and macOS**

- **Validation on real devices is still pending.** Windows and macOS are checked on hosted machines. For an
  earlier version, 0.1.0-rc.3, there is one informal report from a real Windows PC (December 2026): downloading,
  installing and starting worked without errors. It came without details of the computer or a test report, says nothing
  about longer use or Deciplain's own window (new in 0.1.0-rc.4), and does not count as verification. There is no
  report from a real Mac.
  Deciplain does not claim full support for either system.
- The Windows installer is **unsigned**. The macOS app is not signed with an Apple Developer ID or notarized. Both
  systems warn on first use.

**Windows**

- Coding agents are off, and so is signing in to them. Codex and Claude Code cannot work inside Deciplain's Windows
  sandbox, and Deciplain does not weaken the computer's security settings to allow it
  ([details](sandboxes.md#why-windows-refuses-coding-agents)).
- **Window:** Deciplain's own window needs the Microsoft Edge WebView2 Runtime. Without it, or when it cannot start,
  Deciplain opens in a browser window. Several monitors and a changed display scaling have not been tested, and Task
  Manager lists the window as Python.
- **Speed:** in repeated full test runs of 0.1.0-rc.3, two response-time tests each missed their limit once: ending a
  finished reply took 710 ms (limit 250 ms) in one run and 3.02 s (limit 2 s) in another. The replies were complete and
  correct. Another run had no failures.

**macOS**

- **Signing in to agents:** no real account has been tested. The step where Claude Code saves a real sign-in in
  Deciplain's private folder is untested. The sign-in you made in Claude Code itself is in your Keychain, which
  Deciplain does not read, so you connect a separate account
  ([details](sandboxes.md#signing-in-to-claude-code-on-macos)).
- **Resources:** the memory limit for AI-written code is enforced by Deciplain's own measurement, four times a second,
  not by macOS. The process limit counts all your processes, not only the run's
  ([details](sandboxes.md#macos-seatbelt)).
- **Network:** a coding agent cannot reach services on your own Mac, but it can reach other devices on your local
  network. AI-written code has no network at all, so a project whose tests start a local server fails verification on
  macOS ([details](sandboxes.md#coding-agents)).
- **Window:** The app includes an experimental WKWebView window on macOS 14 or later. Older systems use an installed browser.
- **Speed on Apple Silicon:** two response-time tests missed their limits in the final full test run of 0.1.0-rc.3. Accepting a
  message took 535 ms (limit 500 ms), and reading the state of a reply took 73 ms (limit 25 ms). Only the time limits
  failed; no wrong result was seen. Four tests were running at once on three processors; in an earlier run with only
  their group of tests, both passed. The limits were not loosened.

## Changed since 0.1.0-rc.9

| Feature | 0.1.0-rc.11 |
|---|---|
| Linux desktop window | GTK and WebKitGTK, with browser fallback |
| macOS desktop window | Experimental WKWebView on macOS 14 or later |
| Project workspace | File browsing, a resizable terminal and execution output |
| Build verification | Open findings and incomplete review have separate statuses |
| First project | Shared role model selection and direct preview and recovery actions |

The Linux desktop window has been tested on Debian. See the release notes for the checks of the published packages.

## Changed between 0.1.0-rc.8 and 0.1.0-rc.9

| | 0.1.0-rc.8 | 0.1.0-rc.9 |
|---|---|---|
| Starting the work from a chat | "Build this" under the Architect's plan | The request itself starts it; a folder of your own asks once |
| Questions before the work | Written as text | Cards to click, with a recommended answer and **Choose for me** |
| A request that does not belong to the open project | Could start work in the open project | Gets a project of its own |
| A model that failed | Switched off in that project until a terminal command | The chat offers to try it again |

The sandboxes and platform limits are the same as in 0.1.0-rc.8.

## Changed between 0.1.0-rc.7 and 0.1.0-rc.8

| | 0.1.0-rc.7 | 0.1.0-rc.8 |
|---|---|---|
| Starting the work from a chat | No button for it | "Build this" under the Architect's plan |
| Coding tools on Windows | Unavailable, and the first setup did not say so | Still unavailable; the first setup says so, and that they are not needed |
| Model lists | Free and paid models together | Free or All, with prices |

The sandboxes and platform limits are the same as in 0.1.0-rc.7.

## Changed between 0.1.0-rc.6 and 0.1.0-rc.7

| | 0.1.0-rc.6 | 0.1.0-rc.7 |
|---|---|---|
| Window on Linux (KDE with Wayland) | A yellow "W" icon and a second taskbar entry | Deciplain's icon and one taskbar entry |
| Messages to the Architect | Could be answered by the Guide | Reach the Architect |
| A start that fails on Windows | Could show nothing | Shows a message and saves the reason in `start.log` |

The sandboxes, providers and limits are the same as in 0.1.0-rc.6.

## Changed between 0.1.0-rc.5 and 0.1.0-rc.6

| | 0.1.0-rc.5 | 0.1.0-rc.6 |
|---|---|---|
| Look of the application | Dark only | Calmer dark colours, and a light mode |
| Left menu | A row of icons at the bottom | One list: Search, Needs you, Help, Settings |
| Logo and role icons | Moon and compass | DP monogram, with G and A badges |

The sandboxes, providers and limits are the same as in 0.1.0-rc.5.

## Changed between 0.1.0-rc.4 and 0.1.0-rc.5

| | 0.1.0-rc.4 | 0.1.0-rc.5 |
|---|---|---|
| First-run guide | One model for both roles | A model for each role; the same one for both is still possible |
| Online services offered in the guide | 3 | 19, with a search field |
| Checking for models | No sign that a service is slow | Shows progress, says when a service is slow, can be stopped |
| AI-written code changes on macOS | Refused on Macs that do not accept the language setting `C.UTF-8` (seen on macOS 15.3.2) | Run in the same sandbox on those Macs too (CI) |

## Changed between 0.1.0-rc.3 and 0.1.0-rc.4

| | 0.1.0-rc.3 | 0.1.0-rc.4 |
|---|---|---|
| Window on Windows | A window of an installed browser | Deciplain's own window through Microsoft Edge WebView2 (CI evidence only); a browser window when WebView2 is unavailable |
| Window on Linux and macOS | A window of an installed browser | Unchanged |
| Windows update and uninstall | Stops the server | Also closes the window first |

## Changed between 0.1.0-rc.2 and 0.1.0-rc.3

| | 0.1.0-rc.2 | 0.1.0-rc.3 |
|---|---|---|
| AI-written code changes on Windows | Refused | Runs in an AppContainer inside a Job Object, after an isolation probe (CI evidence only) |
| AI-written code changes on macOS | Refused | Runs in a Seatbelt sandbox, after an isolation probe (CI evidence only) |
| Coding agents on Windows | Refused | Still refused: Codex and Claude Code cannot run inside an AppContainer (measured on CI) |
| Coding agents on macOS | Refused | **Experimental**: Seatbelt sandbox with internet only, after an isolation probe (CI: the real commands start; no signed-in run tested yet) |
| Signing in to agents on macOS | Not available | **Experimental**: link and code in Terminal (CI: a stand-in signed in, and the real `claude auth login` showed its link; no real account tested yet) |
| Stop during a reply | Windows waited for the provider or a timeout; every system waited before the first reply | Ends the request at once on every system (CI) |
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
| Window | WebKitGTK, with an isolated browser as fallback | Experimental: WebView2, with an isolated browser as fallback | Experimental: WKWebView on macOS 14 or later, with an isolated browser as fallback |
| Folder dialog, notifications | Yes | Experimental | Experimental |
| AI-written code changes | bubblewrap sandbox | Experimental: AppContainer and Job Object (CI) | Experimental: Seatbelt (CI) |
| Coding agents | bubblewrap sandbox | **Not available**: Codex and Claude Code cannot run inside an AppContainer (see [Sandboxes](sandboxes.md#why-windows-refuses-coding-agents)) | Experimental: Seatbelt with internet only (CI: the real commands start; no signed-in run yet) |
| Coding-agent sign-in from Deciplain | Yes (browser or link and code) | **Not available** (no coding agents) | Experimental: link and code in Terminal (no real account tested yet) |

## How Windows and macOS are checked

On every change, GitHub's free hosted Windows and macOS machines run:

- the platform tests;
- the security mechanism checks;
- on Windows, a build of the installer, followed by a silent install, start, status, stop and uninstall, checking
  that your data folder is kept;
- on macOS (Apple Silicon and Intel), a build of the app and disk image, then the app from the disk image is started,
  checked and stopped;
- the sandbox for model-written code, with its isolation probe and the same attack cases as on Linux;
- the coding-agent sandbox with a stand-in agent: its isolation probe, what the agent may and may not reach, its exit
  code, and that every process of a run ends on cancel, when the agent leaves one behind, and when Deciplain stops;
- the sign-in window: a real console window (Windows) or Terminal window (macOS) running the command, and the sign-in
  runner's result, lock and cancel handling with a stand-in for the provider's command;
- on Windows, an update installed over a running copy and an uninstall while it runs, checking that no process or
  sandbox profile is left and that your data is kept; on macOS, a newer copy that replaces a running one;
- on Windows, Deciplain's own window: opening, sign-in, size, full screen, closing, what the page may not do, and the
  browser window that opens when WebView2 is missing, broken or really uninstalled;
- the full test suite, reported test by test, and a measurement of start-up time, memory and response times on all
  three systems.

### Measured on GitHub's hosted machines

One run of the 0.1.0-rc.3 application code (22 December 2026). Hosted machines are shared and vary between runs, so these
numbers show the order of magnitude, not a guarantee for your computer.

| | Linux (Ubuntu 24.04, x86-64) | Windows (Server 2025, x86-64) | macOS 15 (Apple Silicon) |
|---|---|---|---|
| Start, first time | 1.7 s | 2.5 s | 1.5 s |
| Start, server already installed | 1.8 s | 2.5 s | 1.4 s |
| Memory after start / after 900 requests | 85 / 90 MB | 76 / 88 MB | 106 / 107 MB |
| Page request, median / 95th percentile | 1.1 / 1.2 ms | 1.6 / 13 ms | 1.8 / 2.2 ms |
| Page request with 8 at once, median / 95th percentile | 12 / 28 ms | 11 / 31 ms | 11 / 20 ms |
| Failed requests | 0 | 0 | 0 |

The full test suite on the same code:

| | Linux | Windows | macOS, Intel | macOS, Apple Silicon |
|---|---|---|---|---|
| Passed | 772 | 634 | 652 | 650 |
| Failed | 0 | 0 | 0 | 2 (response-time limits, see [above](#known-limitations-in-010-rc11)) |

Tests that need something a system does not have are skipped there, so the totals differ. A repeat on the
same code gave the same result on Linux and one response-time failure on Windows (633 passed, 1 failed).

Checking AI-written code costs more on Windows: each check starts a new AppContainer twice (once for the isolation
probe, once for the project's tests), a few seconds more than on Linux.

Deciplain's own window compared with a Chrome window, two runs on Windows Server 2025 (23 December 2026):

| | Own window | Chrome window |
|---|---|---|
| Memory of the window (private) | 79 / 79 MB | 140 / 155 MB |
| First start until signed in | 9.7 / 10.4 s | 9.1 / 10.1 s |
| Later start with the server stopped, until signed in | 2.5 / 2.6 s | 1.9 / 3.1 s |

For 0.1.0-rc.9, the platform tests, security checks and package checks passed on GitHub's hosted machines (Windows
Server 2025, macOS 15). No real-device report exists yet.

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
