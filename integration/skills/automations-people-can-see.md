---
name: automations-people-can-see
description: How something that works by itself (a writer, a collector, a schedule, a bot) is built so that its owner can see it, start it and stop it without typing commands.
---

# Automations people can see

When the owner asks for something that works by itself, a hidden command is not enough. They want to see it, and most owners never open a terminal.

## The control page

Build a control page for the owner next to the product, not inside the public site:

- **Now**: on or off, with one switch. What it does at this moment, step by step, live.
- **Next**: when it runs next, with a "Run once now" button.
- **Results**: what it made, with a link to each. What waits for a decision, with Approve and Reject.
- **Problems**: the last failure in one plain sentence, and what to do.
- **Settings**: the schedule, a limit for each month, the key, and whether results go online at once or wait for approval.
- **Try it free**: a demo run with sample answers, clearly marked, without a key and without costs.

## How it is built (Node.js project in web/)

- `web/control/server.mjs`, started with the package script `"control": "node control/server.mjs"`. It uses only what Node.js has built in, no packages, and serves
  the control page (its HTML, CSS and script are files in `web/control/`, styled like the site, with no build step and nothing from other servers).
- Deciplain has a button that starts it. Then the variable `CONTROL_SOCKET` holds a path: listen on that socket file (`server.listen(process.env.CONTROL_SOCKET)`).
  Without the variable listen on `127.0.0.1`, port 4321, and print the address.
- All addresses inside the page are relative (`api/state`, not `/api/state` with a host name). Live steps: ask `api/state` every second while something runs.
- Without `CONTROL_SOCKET`, check that Host is `127.0.0.1:4321` or `localhost:4321`. A request that changes something needs a random token that the server wrote into its own page.
- The worker is one module that the button, the schedule and the command line share. It writes each step with its time to `web/control/data/` (in `.gitignore`), always to a
  new file that then replaces the old one. After a restart nothing is lost, and a lock stops a second run.
- With `CONTROL_SOCKET` real runs work too when `CONTROL_INTERNET` is `1`: `fetch` and `node:https` reach every public `https://` address (no plain `http://`, nothing on this
  computer or the home network). Never tell the owner to start something in a terminal. Only when `CONTROL_INTERNET` is missing, say in one sentence that only demo runs work.
- With `CONTROL_SOCKET`, `npm run build` is not possible: say in one sentence that the website shows new results the next time it is opened in Deciplain.
- Keys are entered on the control page and kept in `web/.env.local`. A page never shows a saved key again, and it is never written to a log.
- Before something costs money, the page says about how much. The monthly limit is checked by the worker and not only by the page.
- Missed runs (the computer was off) are made up once, not many times.
- The public site never links to the control page, and the build never puts it online.

## Tests

- One demo run goes through every step and its result appears on the control page and in the product.
- Off really is off. A second start while it works does nothing. A failure in the middle leaves the product as it was.
