# The Guide and the Architect

In short: **the Guide talks with you. The Architect plans the work and checks it.** If you are not sure who to ask, just
write your message: the Guide passes it on when the Architect is needed.

They are two jobs, not two AI models. You choose the model for each one, and you can change it at any time.

## <span class="dp-guide">The Guide</span>: conversation and coordination

The Guide is your conversational partner. It:

- understands your requests and keeps the context;
- answers questions about status, progress and decisions directly;
- hands analysis, architecture and engineering decisions to the Architect, with the full context;
- brings the Architect's results back to you;
- reads the files a coding agent has finished and gives the Architect a short report, so that the Architect's model has
  less to read. The provider of the Guide's model therefore receives these files.

Each reply says whether the Guide answered directly or handed the question to the Architect. The Guide never stands
in for the Architect: if the Architect's model is unavailable, the work stops safely rather than being done silently
by the Guide's model.

## <span class="dp-architect">The Architect</span>: engineering intelligence

The Architect:

- analyses the project and designs the approach;
- produces a plan of tasks with their dependencies, which Deciplain checks automatically before anything runs;
- says how hard each task is (easy, normal, design or hard), so that Claude Code uses a small model for easy work and its
  strongest one only for hard work. A task that does not pass is corrected with a stronger model;
- delegates bounded tasks to coding agents, where they are available;
- reviews every result that passed the automatic checks, from the Guide's report, and decides on corrections or next steps.
  When a check fails, the coding agent first gets one chance to correct it.

Everything happens only within the permissions you grant. To talk to the Architect directly, choose
**Architect** under the message box.

## Working together

```
 you ──▶ Guide ──▶ Architect ──▶ plan ──▶ (coding agent in a sandbox) ──▶ tests in isolation ──▶ your project
          ▲                        │                                                 │
          └──── results, questions and approvals come back to you ◀─────────────────┘
```

- **Questions.** When information is missing, the roles ask a simple question in the chat. If it is not answered
  within five minutes, that task is parked while independent tasks continue. Silence is never taken as approval.
- **Approvals.** Sensitive steps wait for your explicit approval in the app. The approval is bound to that exact task
  and scope. A model can never approve its own work.
- **Stop & Hold.** Stops all autonomous work at once and keeps every checkpoint. Your explanation goes to the
  Architect for a revised plan. Work resumes only when you choose **Release Hold**.

## Choosing models for the roles

The Architect benefits most from a strong reasoning model. The Guide needs a good conversational model and can be
lighter. Nothing forces a choice: both roles can use the same model, different providers, or local models. See
[AI providers and custom APIs](providers.md).
