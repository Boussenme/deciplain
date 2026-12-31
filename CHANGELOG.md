# Changelog

## 0.1.0-rc.11 (release candidate)

This release improves the desktop workspace, first build setup, recovery and verification of the delivered project.
Windows and macOS remain experimental. The Linux desktop window and local project workflows have been exercised on
Debian; live provider performance and the quality of a newly generated project still depend on the connected tools.
This candidate supersedes the unpublished rc.10 tag and includes the rc.9 improvements recorded below.

- **Desktop windows.** Linux uses GTK and WebKitGTK. macOS 14 and later can use an experimental WKWebView window.
  Windows continues to use WebView2 when it is available. A browser is available as a fallback.
- **Project workspace.** Open project files, an interactive terminal, agent output and problems from the workspace.
  Resize the terminal and switch between shell sessions.
- **Automatic recovery.** Retry explicit temporary provider failures and resume eligible interrupted work. Requests
  with an unknown charge still require the owner's acknowledgement before further build recovery.
- **Stronger planning.** Record whether research returned sources, compare task lists with the owner's request and
  recheck known gaps after plan corrections. Distinguish working integrations from demonstration data.
- **Images and other evidence.** Coding-agent image files can be verified and promoted as binary artifacts. Requested
  pictures are tracked, missing files are reported, and image briefs can specify exact lettering. Image suitability is
  still assessed by the visual review.
- **Quality review.** Check the rendered homepage, examine desktop and phone screenshots and record individual quality
  scores. A completed build can show **Needs work** or **Verification incomplete** when the final review has open findings
  or missing evidence. Existing saved build reports also reflect those findings.
- **Simpler first use.** Select one model for both roles by default, with separate model choices available. Connect
  coding agents and open a project from setup. Project permissions still determine which agents can be selected.
- **Open the result.** Preview the site, open the project folder or control page, and request a correction directly from
  the build result. Recovery refers to the saved build and respects the original project permissions and cost holds.
- **Workshop shutdown.** Wait for an interrupted sandbox command to finish reading its output before clearing its room.
  Verify owner-file and environment isolation, control-page networking on supported Node versions, and the macOS
  installer's native window dependencies in automated checks.

## 0.1.0-rc.9 (release candidate)

Say what you want once, and Deciplain works until it is finished. Windows and macOS builds remain **experimental**. This
release passed automated checks on GitHub's hosted machines; **validation on real devices is still pending**.

- **Say it once.** A request for work in the chat now runs to the end by itself: the Guide hands it over, the Architect
  thinks it through, makes the task list, builds, tests and corrects, and the chat says when it is finished. No button to
  press in projects that Deciplain made. In a folder of your own, it asks once.
- **Questions as cards.** When something new is to be made and only you can decide a point (its look, its content, what it
  may cost), the Architect asks before it starts. You click an answer, write your own, or choose **Choose for me**. After the
  last answer the work starts by itself. Small or clear requests, changes and corrections are not asked about.
- **A last look before "Finished".** A coding tool now compares the whole result with your request and looks at pictures of
  the pages, on a computer and on a phone. What is missing is built by itself, before the chat says it is finished. The
  closing message also says what only you can do.
- **Guides by experts, chosen by themselves.** Deciplain brings 37 guides for design, websites, databases, security, testing, automation, texts and many
  programming languages. It gives each coding task the ones that fit. You do not have to know or choose any.
- **Better websites.** New sites use Tailwind CSS and are written by Claude Sonnet when you use Claude Code. The coding tool sees pictures of three well-known
  sites of the same kind. The judge compares with the same sites and is stricter.
- **The coding tools can use their full ability.** Claude Code and Antigravity can now run commands while they work (build, test, try out) and look at their pages as often as they need. This
  happens in a separate closed room without your sign-in and without internet. For a new website, the Architect says what it is for, and the coding tool decides how it looks.
- **Real-looking pictures.** When you use Antigravity or Codex, they make the pictures for a new website. Otherwise Deciplain looks for free photos. The project keeps a
  list of where each one comes from.
- **The coding tools share the work, so that no limit runs out early.** Claude Code makes the pages, Antigravity searches the web, makes pictures, writes what works
  behind the pages and does the last check. When one tool is missing or at its limit, another one does its part.
- **A control page for things that work by themselves.** When you ask for an automatic writer or something like it, you get a page with on and off, run now,
  live steps and results. The button **Control page** opens it. It has the internet, but it cannot reach your other files, your computer or your home network.
- **Your project folder holds only your project.** The file with Deciplain's rules is now in the hidden folder `.deciplain`
  in your home folder, and new tests are in a normal `tests` folder instead of `checks`.
- **Stop button.** While work goes on, its card in the chat has a **Stop** button. Finished tasks are kept, and **Continue** goes on.
- **Less waiting, and fewer empty tries.** Coding tools are now told which files a project has. Before, some guessed file names
  or waited for a helper, and ended without writing anything. If that still happens, the same model tries once more, and then
  another coding tool that you allowed does the task. Before, the work could stop there.
- **Fixed: the first task of a website could fail although everything was built well.** Deciplain asked for tests that the
  task was not allowed to write. A task may now always bring its tests, and an empty package file needs none.
- **Fixed: finished work could be taken for "limit reached".** A project that itself works with AI limits has these words in its
  files. Deciplain now listens only to what the coding tool says about its own account.
- **Fixed: the last look could wait a long time and get no answer** from Antigravity. It now gets the list of files and a clear amount to read.
- **Fixed: a correction could go to a smaller AI model** than the first try.
- **Two coding tools work at the same time.** While one makes the pages of a new website, another one already begins the next task, for example what works behind the pages. When
  the pages are done, it connects its part to them. All checks and the last look stay the same. If the early part does not fit, the task is done in the normal order.
- **Fixed: the last look could call new AI models and versions "made up"**, only because it did not know them yet. This cost a needless repair.
- **Fixed: files of a half-finished task were lost when the computer was turned off.** The coding tool now gets them back and goes on from there.
- **When the internet is away, the work waits and goes on by itself.** The card in the chat says so. A coding tool that was in the middle of a task keeps its files and
  goes on where it was. Before, it was marked as not available, and only you could bring it back.
- **When a coding tool's service is down**, Deciplain asks it again after a pause. Before, the work stopped when no other coding tool was allowed.
- **Fixed: a change in a bigger project could stop all work.** The Architect was to get the text of every file, and above a certain size this failed. It now gets the
  names of all files and the most important texts, which also costs less.
- **Fixed: an error in Deciplain was shown as "the computer was turned off".** The card now says that it was an error of Deciplain.
- **Fixed: a log file of the background work could grow to hundreds of megabytes.**
- **Empty the folder to start again.** When you delete everything in a project's folder, your next message starts from the
  beginning in the same project. Before, the chat only showed an error. A deleted rules file is put back by itself.
- **Fixed: a project that was stopped after its work was finished** did not start your next request.
- **Fixed: "Architect unavailable" stayed on the screen** after one failed answer, although the next message tries again.
- **Fixed: a new answer did not start the work.** After a model had failed, **Regenerate** or a corrected message only
  gave a text. Now the work starts, unless it was started before.
- **Show models for the fallback too.** In Settings › AI providers, the fallback model now has the same list and search as
  the main model. FloodGate's models can be listed as well; before, their names had to be typed.
- **Fixed: after an update the window could still show the old version**, because the browser kept its copy of the start page.
- **Work that does not belong to the open project gets a project of its own.** Before, a request for something new could
  change the files of the open project.
- **The chat shows the steps**: thinking, task list, building and testing, finished. When something stops the work, it says
  why and what you can do.
- **See the work live.** While it is being built, the chat shows who is working, with which AI model, on which task, the last steps, and the files
  so far. Click a file to read it, also while it is still being written.
- **Fixed: work by a coding tool was refused when its task named a whole folder**, although the files were in that folder.
- **Fixed: a coding tool was stopped after five minutes**, in the middle of a big task. It now has up to one hour for a task,
  and is stopped earlier only when it gives no sign for ten minutes.
- **Fixed: "Continue" did nothing after a task had failed.** The task now gets a new try.
- **Fixed: a text file with code examples in it**, such as a README, was cut off at the first example.
- **Open the folder**: a button under the closing message shows the finished files in your file manager.
- **Fixed: one badly written answer from a model could stop all work**, although the tests had passed. When the Architect's
  answer about finished work cannot be read, Deciplain asks again, and the coding tool does not work a second time.
- **Continue keeps work that passed its tests.** Before, the coding tool could write the whole task again. The card in the
  chat now also says why the work stopped.
- **Fixed: a model that failed for a while stayed switched off in that project.** The chat now has a
  button for it: Deciplain asks the model once more, with one small request, and goes on when it answers.
- **When a provider does not say whether a failed request cost money**, the chat now says so and has a button for it.
  Before, only a terminal command could clear it.
  It also works when many requests failed.
- **A busy provider no longer stops the work to ask about money.** When it says that it did not take a request because it
  has too many, Deciplain counts that request as not charged.
- **A provider that breaks off its reply no longer stops the work.** Deciplain waits 15 and then 30 seconds and asks again, and after three failures it uses
  your fallback model. The provider does not say what such a request cost, so the closing message tells you how many there
  were. This works for every provider, FloodGate too. Deciplain still stops and asks when FloodGate answers with an error
  and does not say what it cost.
- **No internet for a moment no longer stops the work to ask about money.** A request that never left your computer cost
  nothing, and Deciplain now knows that for FloodGate too.
- **A stuck answer is ended after two minutes.** Some providers send empty signs of life for ten minutes and then break
  off. When no part of an answer comes for two minutes, Deciplain asks again and waits up to four minutes; then your
  fallback model does that request. A model that has needed longer before gets more time, and a model on your own computer
  or network has no such limit.
- **Work that was cut off goes on by itself.** When your computer was turned off or the background service crashed, open
  Deciplain and the work continues. If a provider was just writing an answer, Deciplain asks for it again; you may pay for
  that one answer twice, and the closing message counts it. What you stopped or paused stays stopped. After four crashes within an hour it waits
  for **Continue**.
- **Answers nobody can use go to the next model.** When the Architect's plan or review stays unreadable, your fallback
  model is asked. Before, the work stopped.
- **Another coding tool gets a try.** When one tool could not do a task, also after its correction, another tool you allowed
  tries once before the work stops.
- **A small correction at the end no longer holds up a finished project.** If no tool can do it, the closing message says so.
- **Fixed: the card said "Finished" for a moment before the last look.**
- **New websites and apps are built as one whole.** The Architect writes one full description (pages, exact colours, example
  content, what makes it good), and one coding tool builds the complete first version from it. Before, the work was cut into
  many small pieces.
- **Every coding tool now sees your whole request.** Before, it only got the short text of its own task.
- **A strict judge for websites.** Another coding tool, if you have one, looks at the pages on a computer and a phone, gives
  points for design, originality, craft and function, and names every fault. Deciplain has them corrected, in up to three
  rounds. It also finds links and pictures that lead nowhere. The idea comes from the
  [ECC project](https://github.com/affaan-m/ECC) (MIT licence). Thank you!
- **The plan is compared with your request before anything is built.** A new website must have tasks for its real pages and
  their design, and the Guide checks that nothing you asked for is missing. Before, a blog could get ten finished tasks and
  no pages.
- **The website comes first.** For a website, blog, shop or app, the Architect now plans what people see first, with example
  content, and uses one technology for all of it where that is possible.
- **No "Finished" without a check of the whole result.** When the last look fails, Deciplain tries another model, another
  coding tool, and again later. A website with an empty first page is never finished. If nobody could check the result, the
  chat now says so in the first line.
- **Small tasks are reviewed together.** The tests still run after every task. A small task that passes them is taken over
  at once, and the Architect looks at up to three of them in one answer. Hard, big and design tasks, corrected tasks and
  work that needs your approval still have a review of their own. What the Architect finds is corrected before "Finished".
- **The Guide reads finished work first, and the Architect gets a short report** instead of every file. The Guide says what
  each file does and where it has doubts; Deciplain adds the exact lines, the file list and the test results. This makes
  the review cheaper and faster. If the Guide's model cannot do it, Deciplain writes the report itself. The provider of
  the Guide's model now receives these files.
- **Each task gets the AI model that fits it.** The Architect says how hard a task is: easy, normal, design or hard. Claude
  Code then uses its small model (Haiku), its middle model (Sonnet) or its strongest one (Opus). Design work goes to
  Sonnet. When a task does not pass, a stronger model corrects it. The task list in the chat shows the choice and the
  reason. If your account does not have a model, Claude Code's own default is used. Codex still uses its own default.
- **The Architect answers once per task instead of twice**: its review now also says what comes next.
- **Corrections are much shorter.** When the automatic checks find a mistake, the coding tool gets it at once, keeps the
  files it wrote and changes only what is wrong. It is also told before it starts which code the safety check refuses.
- **Finished work is kept.** After a stop, or after **Continue**, Deciplain goes on from the files that a coding tool had
  already written.
- **Fixed: the same desktop message came back every five minutes** while stopped work waited for you. It is now shown once.
- **Fixed: a request could stay with the Guide** when its model wrote a sentence before handing over, or asked questions
  first. "Just do it", "you choose" and similar words now start the work that was asked for before.
- **Write the way you talk.** Requests with spelling mistakes, short sentences ("can you do website for me?"), other
  languages, or only a complaint ("it's not working on my phone") now start work too. When the words alone are not clear,
  work starts only if both the Guide and the Architect understand the message as a request. A question never starts work.
- **Fixed: a second request in the same project could get stuck** at "Make the task list" and never go on.
- **A busy provider only makes the work wait.** When neither your model nor the fallback answers, Deciplain asks again
  after 2, 5 and then every 10 minutes, and goes on by itself. The chat shows the time of the next try. Before, the work
  stopped until you pressed a button.
- **Fixed: a fallback model at FloodGate was never used** when the main model was at another provider.
- **The window stays open.** It no longer locks after an hour without use, or after eight hours. You can still lock it with
  **Lock now**, or choose a time in Settings. The page for a locked window now says in simple words that your work is
  safe, and one button opens it again.
- **An icon near the clock (Linux)** shows whether Deciplain is working, waits for you or is finished. One click opens the
  window. Its menu can pause the work and quit.
- **A question comes to you (Linux)**: a message on your screen says that Deciplain has a question. It stays until you click
  it, close it or answer, and its button opens Deciplain.
- **The computer stays awake while Deciplain is working**, and may go to sleep again afterwards.
- **Pages that people see are built by Sonnet**, also when they are big. A correction still goes to the strongest model.
- **Fixed: the Architect asked you whether to run the tests**, although they had already run and passed. It now always sees
  that Deciplain ran them, and it must decide technical things by itself. Only something that nobody but you can know
  still reaches you, with answers to click and **Choose for me**. After your answer, finished work is not written again.
- **Modern websites instead of plain files (Linux, needs Node.js 20 or newer).** For something new, the Architect now chooses the tools itself, for example Next.js, React,
  Astro or Tailwind. Deciplain downloads the packages, builds the website after every task and gives mistakes back to be
  corrected. Your keys and your other folders stay closed. Projects that exist already keep their rules.
- **It looks before it builds.** With a signed-in Claude Code, Deciplain first searches the internet for the best
  examples and today's tools. Claude Code may also search while it works.
- **The design is checked with pictures.** The coding tool sees how the pages look on a computer and on a phone, and improves them.
- **The Architect chooses the coding tool and the AI model for each task** from those your accounts really have, also in
  Antigravity. Fixed rules are only the backup.
- **Open my project.** A button under the closing message shows the finished pages in your browser. Writing "open it" in the chat does the
  same. There is no command to type.
- **Fixed: a warning about a limit stopped the work**, although the limit was not reached. When a limit is really used up,
  another allowed coding tool goes on, or the work waits and continues by itself. The chat says which tool and when.
- **Fixed: a busy provider gave an error in the chat.** Deciplain now tries again by itself, then asks your fallback model.
- **Unchanged:** Coding agents remain unavailable on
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
