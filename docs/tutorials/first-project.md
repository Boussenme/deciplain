# Tutorial: your first project

This walk-through takes about ten minutes. It uses a small folder of your own and a model for each role. Nothing in your
folder changes until step 6, which is optional.

## Before you start

- Deciplain is installed ([Download](../download.md)) and you have finished the [first start](../getting-started/first-start.md).
- Both roles have a model. If not, choose **Set up models** in the chat. A local model works fine for this
  tutorial.
- You have a small project folder, for example a script with a README.

## 1. Watch the demonstration (optional)

**See a demonstration**, from the first-run guide or **Help**, plays a recorded, simulated project: planning, a
failed test and its correction, an approval, and a safe stop. It sends nothing to any service, so it is a safe way to
see what the views mean.

![The offline demonstration](../screenshots/demonstration.png){ .dp-shot }

## 2. Open the folder

Choose **Open Folder** and pick your folder in the system dialog. Give the project a name, then choose
**Open Project**. The project opens **read-only**.

## 3. Talk to the Guide

Ask something about the project, for example: *What does this project do, and what would you change first?* The
Guide answers directly or hands the question to the Architect. Each reply says which happened.

![A conversation](../screenshots/conversation.png){ .dp-shot }

## 4. Ask the Architect for a plan

Choose **Architect** under the message box and write, for example: *Plan how to add an `--output` option, with tests.* The Architect replies with a plan of tasks and their dependencies. Deciplain checks the plan before anything
can run. Open **Tasks & Evidence** to see the plan as a graph.

## 5. Look at the controls

Open **Settings → Project Controls**:

- **Permissions & Approvals** shows what the project may do. It is still read-only.
- **Diagnostics** shows whether each role's provider is reachable.
- **Pause**, **Stop**, **Suspend AI access** and **Revoke** are explained in
  [Projects and permissions](../guide/projects.md#pause-stop-suspend-and-revoke).

## 6. Let the Architect build it (optional)

1. Press **Build this** under the Architect's plan.
2. Read the window: what is built, which folders may change, and how the work is checked.
3. Choose **Allow and start building**.

The chat shows how many tasks are done. **See the tasks** opens every step with its changes and tests. Each change is
tried in a sandbox first and is applied only after the tests pass. You can stop at any time in **Settings → Project
Controls**.

You need no coding tool for this. If you use Codex, Claude Code or Antigravity on Linux, sign in under
[Connected accounts](../guide/connected-accounts.md) first; the window then offers them.
