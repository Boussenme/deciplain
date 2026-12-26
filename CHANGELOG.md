# Changelog

## 0.1.0-rc.9 (release candidate)

Say what you want once, and Deciplain works until it is finished. Windows and macOS builds remain **experimental**. This
release passed automated checks on GitHub's hosted machines; **validation on real devices is still pending**.

- **Say it once.** A request for work in the chat now runs to the end by itself: the Guide hands it over, the Architect
  thinks it through, makes the task list, builds, tests and corrects, and the chat says when it is finished. No button and
  no question in projects that Deciplain made. In a folder of your own, it asks once.
- **Work that does not belong to the open project gets a project of its own.** Before, a request for something new could
  change the files of the open project.
- **The chat shows the steps**: thinking, task list, building and testing, finished. When something stops the work, it says
  why and what you can do.
- **Open the folder**: a button under the closing message shows the finished files in your file manager.
- **Fixed: one badly written answer from a model could stop all work**, although the tests had passed.
- **Fixed: a model that failed for a while stayed switched off in that project.** The chat now has a
  button for it: Deciplain asks the model once more, with one small request, and goes on when it answers.
- **When a provider does not say whether a failed request cost money**, the chat now says so and has a button for it.
  Before, only a terminal command could clear it.
- **Fixed: a request could stay with the Guide** when its model wrote a sentence before handing over, or asked questions
  first. "Just do it", "you choose" and similar words now start the work that was asked for before.
- **Unchanged:** the Architect cannot search the internet; it uses what its model knows. Coding agents remain unavailable on
  Windows. The Windows installer is still **unsigned**, and the macOS app is not signed with an Apple Developer ID.
- **Tested with simulated models only.** Building from the chat was not tested with a real model. Small models may not be
  able to make a usable task list; Deciplain then says so.

## 0.1.0-rc.8 (release candidate)

Start the work from the chat, find free models easily, and see which coding tools are optional. Windows and macOS builds
remain **experimental**. This release passed automated checks on GitHub's hosted machines; **validation on real devices
is still pending**.

- **Build this.** A button under the Architect's plan starts the work. One window shows what is built, which folders may
  change, how it is checked and who writes the code, and asks once. It works in an empty folder and without any coding
  tool. The chat then shows the progress and says when the work is finished.
- **Free models are easy to find.** The model lists open on **Free** when the provider lists models at no cost, and every
  model shows its price. Models with a price per request are no longer called free.
- **The first setup shows the coding tools** (Codex, Claude Code, Antigravity), whether each is ready, and says that you
  can continue without them.
- **A plan with extra words around it is understood.** Smaller models often write a sentence before the plan. When a model
  gives no usable plan, Deciplain asks again a limited number of times, then says so and offers to choose another model.
  Before, the work stopped and only "Architect unavailable" was shown.
- **Fixed: "Architect unavailable" after the Architect had answered.**
- **Fixed: a first plan that failed its checks was requested again and again** while the background work was running.
- **Fixed: the Tasks page showed the names of models you had not chosen.** The internal names of the two roles no longer
  appear in handoff notes.
- **Contact:** Help and the first setup show contact@boussen.me. The link opens your own email program; Deciplain sends
  nothing itself.
- **Tested with simulated models only.** Building from the chat was not tested with a real free model. Small models may
  not be able to make a usable plan; Deciplain then says so.
- **Unchanged limits.** Coding agents remain unavailable on Windows. The Windows installer is still **unsigned**, and the
  macOS app is not signed with an Apple Developer ID.

## 0.1.0-rc.7 (release candidate)

The right icon on Linux, clearer words, and a message when Windows cannot start Deciplain. Windows and macOS builds
remain **experimental**. This release passed automated checks on GitHub's hosted machines; **validation on real devices
is still pending**.

- **Linux: one Deciplain in the taskbar, with the right icon.** On KDE with Wayland the window showed a yellow "W" and
  stood next to the menu icon as a second application. The menu entry now matches the window's real name.
- **Linux: a new logo appears at once** after an update. Before, KDE kept showing the old one until the next login.
- **The Architect button reaches the Architect.** Messages sent with it, or starting with "Architect,", could be answered
  by the Guide instead.
- **Clearer words.** "Auto" is now **Guide**, "Ready" is **No work running**, and the menu says "Plan and build projects
  with AI". The money left in your provider account is shown in **Details** only, because it looked like a limit set by
  Deciplain.
- **Easier to read.** Larger and lighter small text. The left menu stays visible in smaller windows, and the start page
  lists your last conversations when the menu is closed.
- **Windows: a failed start is no longer silent.** When Deciplain cannot start, it now shows a message and saves the
  reason in `%LOCALAPPDATA%\Deciplain\start.log`. Before, some errors showed nothing after a click.
- **Windows and macOS: clearer diagnostics.** They said that support for the system "is in development" and that
  bubblewrap, a Linux program, was missing. They now say that Deciplain runs there as an experimental version, and name
  the system's own sandbox.
- **Unchanged limits.** Coding agents remain unavailable on Windows. The Windows installer is still **unsigned**, and the
  macOS app is not signed with an Apple Developer ID.

## 0.1.0-rc.6 (release candidate)

A new look for the application and a new logo. What Deciplain does is the same as in 0.1.0-rc.5. Windows and macOS builds
remain **experimental**. This release passed automated checks on GitHub's hosted machines; **validation on real devices
is still pending**.

- **A calmer design.** Softer dark colours, the Hanken Grotesk and JetBrains Mono fonts, and flat panels.
- **Light mode.** Choose Dark, Light or System under **Settings → Appearance**. Dark stays the default.
- **A simpler left menu.** Search, **Needs you** (called Decisions before), Help and Settings are one list. All
  projects are in the project menu at the top, and **Project Controls** is under **Settings**.
- **A cleaner conversation.** The buttons and time of a message appear when you point at it. A new conversation starts
  with one question and three suggestions.
- **A new logo:** the DP monogram, with a G badge for the Guide and an A badge for the Architect, in lavender and mint.
- **Unchanged limits.** Coding agents remain unavailable on Windows. The Windows installer is still **unsigned**, and the
  macOS app is not signed with an Apple Developer ID.

## 0.1.0-rc.5 (release candidate)

A clearer first-run guide, and a fix for Macs on which Deciplain refused to run code written by a model. Everything else
works as in 0.1.0-rc.4. Windows and macOS builds remain **experimental**. This release passed automated checks on
GitHub's hosted machines; **validation on real devices is still pending**.

- **The Guide and the Architect each choose their own model.** The first-run guide now shows one list per role. Before,
  a model chosen once was used for both. Using the same model for both is still possible, as a separate choice.
- **16 more online services to choose from:** Google Gemini, Mistral, DeepSeek, xAI, Groq, Hugging Face, NVIDIA,
  Together AI, Fireworks AI, Cerebras, Cohere, Moonshot AI, Z.ai, Qwen, MiniMax and Ollama Cloud, with a search field and
  a link to where each one creates keys.
- **Checking for models is faster and clearer.** Model lists are downloaded compressed (OpenRouter's is about eleven times
  smaller). The guide shows what it is doing, says so when a service is slow, and can be stopped. A saved key is
  shown as saved instead of being asked for again.
- **New icons for the two roles:** a moon that is also a speech bubble for the Guide, and a drafting compass for the
  Architect.
- **macOS: code written by a model also runs on Macs that do not accept the language setting `C.UTF-8`.** There, Python
  added a variable of its own, and Deciplain's sandbox check refused to run the code. No protection was lost, and no
  sandbox rule changed. Found on a hosted Mac with macOS 15.3.2; 0.1.0-rc.4 has this fault. The sandboxes are now also
  checked with the Python inside the app.
- **Unchanged limits.** Coding agents remain unavailable on Windows. The Windows installer is still **unsigned**, and the
  macOS app is not signed with an Apple Developer ID.

## 0.1.0-rc.4 (release candidate)

On Windows, Deciplain now opens in a window of its own instead of a browser. Everything else works as in 0.1.0-rc.3.
Windows and macOS builds remain **experimental**. This release passed automated checks on GitHub's hosted machines;
**validation on real devices is still pending**.

- **Deciplain has its own window on Windows.** It no longer opens in Chrome or Edge: the same interface now runs in a
  normal desktop window with Deciplain's taskbar button, using the Microsoft Edge WebView2 Runtime that is part of
  Windows. The window appears at once while the local server starts, remembers its size and position, comes to the
  front when you start Deciplain again, and has full screen on F11. Closing it leaves running projects alone. Without
  the WebView2 Runtime, or when it cannot start, Deciplain opens in a browser window as before. Checked on GitHub's
  Windows Server 2025 machines (*CI* evidence), not yet on a real desktop.
- **The window is locked down.** It loads only Deciplain's own local address; links open in your usual browser.
  Developer tools, messages between the page and the program, saved form entries and permission requests (camera,
  location and so on) are off. The window has its own trusted-device key and pairs itself at the first start.
- The Windows installer closes the window before it updates or removes Deciplain.
- **Linux and macOS keep their browser window.** Nothing changes there: Deciplain opens in an installed browser with a
  clean profile of its own.
- **Unchanged limits.** Coding agents remain unavailable on Windows. The Windows installer is still **unsigned**, and the
  macOS app is not signed with an Apple Developer ID.

## 0.1.0-rc.3 (release candidate)

Windows and macOS can now check AI-written code changes in a sandbox of their own, and macOS can run coding agents as
an experiment. Coding agents stay off on Windows. Windows and macOS builds remain **experimental**: they have passed
automated checks on GitHub's hosted machines, not on real desktops. Linux remains the release-candidate platform.

- **Sandbox for model-written code on Windows and macOS.** Code a model wrote now runs on Windows in a new
  AppContainer inside a Job Object for every run, and on macOS in a deny-by-default Seatbelt profile. Before each
  verification, a probe runs in exactly that sandbox and must show that it has no network, cannot read or write your
  files and cannot reach Deciplain's process. If the probe finds anything, nothing runs. Checked so far only on
  GitHub's hosted Windows Server 2025 and macOS 15 machines (*CI* evidence), not yet on a real desktop. See
  *Sandboxes* in the reference documentation.
- **Coding agents on macOS (experimental).** A trusted launcher runs the agent in a Seatbelt profile with internet
  access only. Your computer's own services, its network address, your files, your keychain and your environment
  stay out of reach. Every process of a run ends when the agent ends, when you cancel, or when Deciplain stops. Agents
  run only after a probe through the same launcher finds nothing else reachable, and never without a sandbox. On
  GitHub's macOS machines the real Codex and Claude Code commands start in it, and Codex reads its sign-in from the
  run's private profile; no signed-in run has been tested yet.
- **Coding agents stay off on Windows.** Deciplain's AppContainer isolates an agent as intended, but Windows does not
  let programs in it open `NUL`, create the named pipes Node.js uses, or read the root of the system drive. On
  GitHub's Windows machines Codex stopped at start-up; Claude Code's own program started, but Git and Git Bash, which
  it needs for its work, could not. Lifting this would weaken the whole computer's security settings, so Deciplain
  refuses coding agents on Windows and says why.
- **Connected-account sign-in on macOS (experimental).** The link-and-code sign-in opens in Terminal; the browser
  sign-in stays Linux-only. Claude Code's own sign-in runs inside the coding-agent sandbox, with only its private
  terminal added. With no Keychain in reach, Claude Code keeps the sign-in in the account's private profile folder,
  where its checks and runs can read it, and never in a Keychain the sandbox cannot reach. On a Mac, "this computer's
  sign-in" for Claude Code is reported as not confirmable, because it lives in your Keychain, which Deciplain does not
  read. On GitHub's macOS machines a stand-in command signed in this way and the real `claude auth login` showed its
  link. Not yet tested with a real account.
- **No sign-in where agents cannot run.** On Windows, Deciplain no longer opens a sign-in for Codex, Claude Code or
  Antigravity, since no check or run could use it, and it says why. An account made earlier shows as "Cannot be
  confirmed", with the reason.
- **Stop ends a request at once on every system.** On Windows, Stop waited until the provider sent something or the
  read timed out, because closing the connection did not wake a read that was waiting for data; on every system,
  Stop before the provider's first reply waited for the read timeout. Stop now closes the request's own connection
  at the system level and returns at once; the request is never sent again, and since it was sent, any charge for it
  is still recorded as unresolved.
- **macOS sandbox limits.** Model-written code on macOS now has a process limit and a memory limit (2 GiB per process,
  measured by Deciplain four times a second, since macOS refuses kernel memory limits), and a process that leaves
  the run's session still ends with the run.
- **Response times on Windows.** Project data is kept in a write-ahead log that stays between connections instead of
  being folded back and deleted every time one closes. Every write is still saved to disk before it counts. On
  GitHub's Windows machines a recorded step became about twice as fast.
- **Provider timing.** The time a provider took no longer includes Deciplain's own record of sending the request. A
  stream that stops answering at the overall deadline is reported as the deadline, not as a read timeout.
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
- **Known: some response-time tests miss their limits on busy test machines.** In the final full test run on GitHub's
  Apple Silicon machine, 650 tests passed and 2 failed: accepting a message took 535 ms (limit 500 ms) and reading the
  state of a reply took 73 ms (limit 25 ms). Linux, Windows and Intel Macs had no failures in that run. When the same
  code was tested again, one Windows test failed: ending a finished reply took 710 ms (limit 250 ms). Only time limits
  failed; no wrong result was seen. These runs have four tests going at once on three or four processors. The limits
  were not loosened.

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
