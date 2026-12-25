# First start

Deciplain is installed. This page shows what you see when you open it, and what to click.

**You need no Deciplain account.** There is nothing to sign up for.

## 1. The welcome screen

![The welcome screen](../screenshots/welcome.png){ .dp-shot }

Deciplain gives you two helpers:

- the **Guide** talks with you;
- the **Architect** plans the work and checks it.

Each helper needs an **AI model**, the "brain" that writes the answers. Deciplain does not include one: you connect the
one you want.

- **Just looking?** Choose **See a demonstration**. It is a recorded example. It needs nothing and sends nothing.
- **Ready to use it?** Choose **Connect a model** and go on with step 2.

You can also choose **Skip for now** and connect a model later in **Settings → AI providers**.

## 2. Choose where the AI comes from

![Choosing a provider](../screenshots/choose-provider.png){ .dp-shot }

| Choose | If |
|---|---|
| **Popular online provider** | You want the usual way. You need an account with a service such as OpenRouter, OpenAI, Anthropic or Google Gemini. |
| **Local models** | You already run AI on this computer with Ollama, LM Studio, llama.cpp or vLLM. It is free and private, and needs no key. |
| **Custom API provider** | Your service is not in the list and gave you an address to use. |

**Not sure?** Choose **Popular online provider**, then **OpenRouter**. It is one account for many models, and it
lists some of them as free. The other services set their own prices and may ask you to pay.

Then choose **Continue**.

## 3. Paste your key

An online service gives you an **API key**: a long secret text, like a password, that lets Deciplain use your account.

1. Choose your service in the list. Deciplain shows a link to the page where you create a key.
2. Sign in there, create a key and copy it.
3. Go back to Deciplain, paste the key and choose **Check for models**.

Never share your key with anyone. Deciplain keeps it in your computer's password store and sends it only to that service.

## 4. Choose the models

![Choosing a model for each role](../screenshots/choose-models.png){ .dp-shot }

Click one model for the Guide and one for the Architect. (The names in this picture are only examples.) To keep it simple, tick **Use the same model for the Guide and
the Architect**. Then choose **Use these models**.

**Want to pay nothing?** Keep **Free** selected above the list. It shows only the models that your service lists at no
cost. **All** shows the others too, each with its price.

## 5. Coding tools: you can skip this

![The coding tools step on Linux](../screenshots/coding-tools.png){ .dp-shot }

Deciplain now shows three programs that can help with writing code: **Codex**, **Claude Code** and **Antigravity**. If
you do not use them, choose **Continue without them**: the Architect writes the code itself.

On Windows these programs do not work with Deciplain yet, and you do not need them.

Do you use another coding tool? Write to us at [contact@boussen.me](mailto:contact@boussen.me).

## 6. Open a folder and say hello

1. Choose **Open a folder**, pick the folder of your project, then choose **Open Project**. If you have no folder yet,
   choose **Start a project**, type a name and choose **Create Project**.
2. Type a message, for example: *What is in this project?*
3. Press Enter. The Guide answers.

![A conversation; the replies in this picture are test answers](../screenshots/conversation.png){ .dp-shot }

**Your files are safe.** A folder of your own starts **read-only**: the helpers can read it and talk about it, but they
cannot change anything until you allow it. To have something built, just say it, for example: *Make me a small word counter
in Python.* See [Your first project](../tutorials/first-project.md).

That is everything you need. Next, try [Your first project](../tutorials/first-project.md).

## If something does not work

- **The window asks for an unlock code:** it was closed for safety, after one hour without use or eight hours in total.
  Open Deciplain again from your menu. Nothing is lost.
- **No answer comes:** the reply says why. You can change the key or the model in **Settings → AI providers**.
- **Anything else:** see [Troubleshooting](../troubleshooting.md).

## For people who want the details

- When it opens, Deciplain starts a small server that listens on this computer only (`127.0.0.1`), checks that the server
  is really its own, and signs the window in through this computer's *trusted device*, whose key is in your system
  keyring.
- The Guide and the Architect can use different providers. Prices and "free" labels are shown only as the provider lists
  them. See [AI providers and custom APIs](../guide/providers.md).
- Checking for models reads the provider's list and sends no message.
- Deciplain never scans your disk by itself. What a project may do is set in **Settings → Project Controls →
  Permissions & Approvals**.
