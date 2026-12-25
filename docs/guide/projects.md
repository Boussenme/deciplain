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

## From one message to finished work

Say what you want, in your own words. For example: *Make me a small program that adds up my expenses.* You do not have to
press anything else:

1. **The Guide** hands your request to the Architect. The handoff note in the chat shows what it passed on.
2. **The Architect** thinks it through and chooses a good way to do it.
3. It makes a list of tasks, writes the code and runs the tests. When a test fails, it corrects the work and tries again.
4. The chat says **Finished**, with what was made and where the files are.

You can close the window meanwhile. If something needs you, the chat says what it is.

When a model stops answering, Deciplain switches it off in that project. The chat then offers to try it again or to choose
another model. When the provider did not say whether a failed request cost money, look at your account there first, then
press **I checked, go on**. Nothing is sent before that.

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

### What it cannot do

- **It does not search the internet.** The Architect uses what its model already knows.
- **It runs Python tests only.** In a JavaScript project the project's own tests are not run.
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

| Control | Effect |
|---|---|
| **Pause** | Pauses autonomous steps. Chat stays available. |
| **Stop** | Stops the project's background worker cleanly. Chat stays available. |
| **Suspend AI access** | Stops every model call for the project, including chat, until you restore it. Records are kept. |
| **Revoke** | Permanently ends the project's permissions and stops every model call. New permissions must be saved to continue. |

## Usage and cost

Deciplain sets no usage limits, message limits, budgets, spending caps or expiry of its own. Usage and billing stay
with your provider account. Deciplain records each call and shows its cost as the provider reported it, as an
estimate from the provider's listed prices, or as unknown.
