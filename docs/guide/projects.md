# Projects and permissions

A project is a folder on your computer that you choose. Deciplain keeps the project's conversations, plans,
decisions and history in its own state folder, never inside your project folder.

## Opening a project

- **Open Folder**: an existing folder. The system's own folder dialog opens. Deciplain never scans your disk.
- **New Project**: a new, empty folder.

System folders, credential folders (such as `.ssh` or `.gnupg`) and Deciplain's own state folder cannot be opened as
projects.

## Conversations

Each project keeps its conversations. When you start a new conversation, Deciplain carries over your objective, the
completed tasks, the approved decisions and the open questions, so you can change topic without losing track.

## Workspace tools

Use **Terminal** in the conversation header or press <kbd>Ctrl</kbd>+<kbd>`</kbd> to show or hide the console.
On Linux and macOS, opening Terminal starts a shell in the project folder with your local account permissions.
Use **+** to open another shell and the session list to switch between them.
Hiding the console leaves your shells running. Closing a shell or switching to another project ends its session.
Drag the top edge up or down to resize it. You can also focus the divider and use the arrow keys. Deciplain remembers the height.
**Agent output** and **Problems** are available in the console and from the command search.

To inspect project files, click **Files** in the conversation header. For Git projects, **Changes**
shows the working tree compared with the last commit. For other projects, it shows changes reported or saved by Deciplain,
with a comparison when an earlier version is available.

## From one message to finished work

Say what you want, in your own words. For example: *Make me a small program that adds up my expenses.* You do not have to
press anything else:

1. **The Guide** hands your request to the Architect. The handoff note in the chat shows what it passed on.
2. **The Architect** thinks it through and chooses a good way to do it. When something new is to be made, it may first ask
   you up to four questions, for example what it should look like. Click an answer, write your own, or press **Choose for
   me**. The work starts after the last answer.
3. It makes a list of tasks, writes the code and runs the tests. When a test fails, it corrects the work and tries again.
4. The chat says **Finished**, with what was made and where the files are. Press **Open my project** to see it in your browser,
   or write *open it*. A project without pages opens its folder instead.

While it works, the chat shows what is happening **now**: who is working, the last steps, and **Files so far**. Click a file to
read it. A file marked *being made* is still in a separate copy. It comes to your folder when its task has passed the tests.

You can close the window meanwhile. If something needs you, the chat says what it is. Your computer does not go to sleep
by itself while Deciplain is working. Closing the lid still puts a laptop to sleep.

**The icon near the clock** (Linux) shows how it goes: a blue dot means working, yellow means it waits for you, green
means finished. Click it to open Deciplain. A right click shows **Pause work** and **Quit**. The step that is running at
that moment is still finished and saved.

**When Deciplain has a question** while the icon is there, a message appears on your screen. It stays until you click it,
close it or answer. Click **Open Deciplain** in it to see the question.

When a provider breaks off a reply, reports that the model is temporarily unavailable, or is too busy, Deciplain tries
again by itself, and after three failures it uses your configured fallback model if available. An unknown charge stays
on record. When no part of an answer comes for two minutes, it ends that request and asks again; if that happens
twice, your fallback model does the request. When that one does not answer either, the chat says **AI provider is busy** and when the next try is.
Deciplain then asks again every few minutes and goes on by itself. You can also press **Try now** or choose another model.
Only when a model really cannot be used, for example because your key or your credit is not accepted, does it wait for
you. If the chat says that nobody knows whether a request cost money, look at your account there first, then
press **I checked, go on**. Nothing is sent before that. A provider that says it is too busy to take a request
did not charge for it, so Deciplain does not ask you about that. It does not ask either when the internet was away and the
request never left your computer.

When an answer failed or you do not like it, choose another model or press **Regenerate**. If your message asked for work
that has not started yet, the new answer starts it.

A question is only answered. *How does this work?* or *What would you change?* never starts work.

### Where the work happens

- **In a project that Deciplain made** (**New Project**), the work starts by itself.
- **When the request is about something else** than the open project, Deciplain makes a new project for it and opens it.
  Your open project is not changed.
- **In a folder of your own** (**Open Folder**), Deciplain asks once before it changes files. Choose **Allow and start**.
  The window shows which folders may change, how the work is checked and who writes the code. After that, work in this
  folder starts by itself too.

Coding tools that you installed and signed in to (Codex, Claude Code, Antigravity) may write the code in projects that
Deciplain made, with your account. Without them, the Architect writes the code.

### The last look

Tests show that something works. They cannot see that a part you asked for was forgotten, or that a page looks broken on a
phone. So before the chat says **Finished**, one of your coding tools (Claude Code or Antigravity) gets a copy of the whole
project with pictures of its pages, and compares it with your request. If something is missing, the Architect makes the
tasks for it, and the work goes on by itself. This happens at most twice for one request, and not for small changes.

The closing message says what the last look found, and what only you can do, such as adding your own account or key. A last
look uses a little of the limit of your coding tool. It is the opinion of an AI: it can miss something, and it does not know
your taste.

When no coding tool can look, for example because a limit is used up, Deciplain tries again later by itself. If it never
works, the chat does not say **Finished** but **Built, but nobody has checked the whole result**. A website whose first page
is still empty is never called finished.

### New websites and apps

A new website is not cut into small pieces. The Architect writes down what the site is for and what must be true in the end, and one coding tool
builds the complete first version, with your own words in front of it. How the site looks is the decision of the coding tool, unless you asked for something certain. Then a strict judge looks at the pages on a computer and a phone. When
you allowed two coding tools, the one that did not write the site is the judge. It gives points from 1 to 10 for design,
originality, craft and function, and what it finds is corrected, in up to three rounds.

For a new website, Deciplain also prepares these things by itself:

- **Real sites to compare with.** The Architect names three well-known sites of the same kind. Deciplain opens their home pages once, in a closed-off browser, and
  shows pictures of them to the coding tool and to the judge. They are there to learn from, not to copy. A site that asks whether you are a robot is left out.
- **Pictures.** With Antigravity or Codex, their own picture tools make them, and this uses your limit there. Antigravity is asked first, and Codex makes
  what is still missing. Without both, Deciplain searches three public collections (Openverse,
  the WordPress photo collection and Wikimedia Commons) for photos that are free for everybody. Only short search words such as "shirt" are sent. The
  list `web/public/photos/photos.json` says how each picture was made. Pictures nobody used are removed at the end.
- **A workshop.** Claude Code and Antigravity can run commands while they work: build the site, test it, try it out, and look at its pages on a computer and a phone, as often as
  they need, for up to an hour. This happens in a separate closed room that holds only a copy of your project. Your sign-in, your other files and the internet are not in that
  room, so a command cannot read or send them. This works on Linux.
- **Two tools at the same time.** While one coding tool makes the pages, another one already begins the next task on a copy of its own. When the pages are
  done and checked, it connects its part to them, and that is checked as well. If the early part does not fit, the task is done in the normal order. This needs two coding
  tools that you allowed for the project.

### Guides for the coding tools

Deciplain brings guides by experts for many kinds of work: design, websites, databases, security, testing, automation, texts and programming languages. It
chooses the ones that fit a task and lays them beside the copy of your project. They never become part of your project.

### A control page for automatic things

When you ask for something that works by itself, such as a writer for a blog, your project gets a control page: on and off, run now, live steps, results, approve or
reject. Press **Control page** under the closing message, or write *open the control page*.

Deciplain runs this program in a closed area. It has the internet, but it sees only the website's folder of your project and cannot reach other files, your computer or
your home network. It needs Node.js 24 or newer for the internet; with an older one, only practice runs work. It works while Deciplain is running. A practice run is free. Real work uses
your own key of an AI service, which you enter on the control page; that service charges you.

### Before the work starts

Deciplain compares the task list with your request. A new website must have tasks for its real pages and their design, and
the Guide looks for parts you asked for that are in no task. Then the Architect corrects the list once.

### Starting again from nothing

Delete everything in the project's folder and send your message again. Deciplain sees that the folder is empty and starts
from the beginning in the same project, without a question. It never deletes your files itself. Your old chats and the
recorded costs stay; the old task list no longer counts. Work that is still running is not interrupted: press **Stop** first.

### What is in your folder

Only your project: its code, its `README.md`, and a `tests` folder with the tests the AI wrote. The tests belong to the
code, so they go with it when you copy or share the project.

What Deciplain itself needs is not in your project. The rules of each project (`verification_contract.json`: which files
may be changed, and how the work is checked) are in the hidden folder `.deciplain` in your home folder, as other coding
tools do it. If that file is lost, Deciplain puts it back. If somebody changed it, nothing is sent until you save the
permission again. In a project from an older version the file moves there by itself at your next message, when no work is
running and the project does not use Git. A folder named `checks` from before stays as it is.

### Modern websites and the internet

A new project uses the internet by itself, like every modern builder does. You do not have to set anything:

- **It looks things up.** If you use Claude Code, the AI first searches for the best examples of what you want and for today's tools. Your
  request is used for that search.
- **It uses modern tools**, such as Next.js, React or Tailwind. Deciplain downloads their packages from the public npm registry, and
  builds the website after every task.

Your keys and your other folders stay closed. The downloaded packages run in an area of their own, without a network.

This works on **Linux** when **Node.js** 20 or newer is installed. On other computers Deciplain makes simple files without packages. The first
download can take some minutes. A project that exists already keeps its rules.

### Which AI does the work

The Architect sees the coding tools and models that your accounts really have, and chooses the best one for each task. The task
list in the chat shows its choice. When the limit of a coding tool is used up, another one that you allowed goes on. If there is
none, the work waits, says until when, and continues by itself. When all your tools have reached their limits, it goes on with the first one
whose limit is new. It never buys more usage.

The tools share the work: Claude Code makes what people see, Antigravity searches the web, makes pictures, writes what works behind the pages and does the
last check, and Codex helps with difficult logic and with pictures. When one is missing, another one does its part.

### What it cannot do

- **It searches the internet only through Antigravity or Claude Code.** Without them, the Architect uses what its model knows.
- **It cannot start programs for you.** **Open my project** shows pages, not a program that has to run, such as a shop with its own server.
- **In an older project, or without Node.js, it runs Python tests only.** The project's own JavaScript tests are not run.
- **It does not publish, deploy or buy anything.**
- **Small free models often cannot write a task list that Deciplain can use.** The chat then says so and offers to choose
  another model.

If the Architect only answered with a plan and you want it built, write *build it*, or press **Build this** under the plan.

## Permissions

A folder of your own starts **read-only**: the Guide and the Architect can read, talk and plan. A project that Deciplain
made may be changed after your first request for work in it. You can see and change all this in **Settings → Project
Controls → Permissions & Approvals**:

- **Which models a project may use.** A permission names the approved model routes. Changing a role's provider or
  model later never widens an existing permission: a new route needs your approval.
- **Scoped writes.** Optional: the permission to change files. The chat asks for it when it is needed. Coding
  tools are not available on every system (see [Platform support](../reference/platform-support.md)); without them the
  Architect writes the code. Changes are limited to the paths you allow. A change is
  applied only after the project's own tests pass in an isolated copy.
- **Background work.** **Start background work** lets the Architect continue through approved tasks while you do
  something else, even with the window closed.

**Save permissions** signs them with this installation's key. A permission is bound to the project, its folder, the
approved actions, the approved model routes and the plan.

## Pause, stop, suspend and revoke

If your computer was turned off in the middle of the work, open Deciplain again: the work goes on by itself. If an
AI provider was just writing an answer at that moment, Deciplain asks for it again. You may then pay for that one answer
twice; the closing message says how many requests have an unknown cost.

If the internet goes away, the work waits, and the card in the chat says so. When the connection is back, it goes on by itself, usually
within seconds. A coding tool that was in the middle of a task keeps its files. This is also so when the computer was turned off.

While something is being built, the card in the chat has a **Stop** button. Afterwards, the same card has **Continue**.
You can first write what should be different; the work goes on when you press **Continue**.

| Control | Effect |
|---|---|
| **Pause** | Pauses autonomous steps. Chat stays available. |
| **Stop** | Stops the work at once. Finished tasks are kept; the task that was running starts again from its beginning when you go on. Chat stays available. A new message does not end the stop, unless all work was finished already. |
| **Suspend AI access** | Stops every model call for the project, including chat, until you restore it. Records are kept. |
| **Revoke** | Permanently ends the project's permissions and stops every model call. New permissions must be saved to continue. |

## Usage and cost

Deciplain sets no usage limits, message limits, budgets, spending caps or expiry of its own. Usage and billing stay
with your provider account. Deciplain records each call and shows its cost as the provider reported it, as an
estimate from the provider's listed prices, or as unknown.
