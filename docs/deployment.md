# Deployment

The web app runs on [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud), which is free and needs no container. A laptop is the fallback.

**Status on 15 December 2026:** deployed at [tuberia-research.streamlit.app](https://tuberia-research.streamlit.app), from `main`, with Python 3.12. The demo asks for a code, and changes to a connected account are on. Checked in a browser at 1440 and 390 px: the code screen, a wrong code, the connection page and the logo.

## Keys you need

| Service | Needed? | Where it comes from | Setting |
| --- | --- | --- | --- |
| OpenRouter | Yes | [Keys page](https://openrouter.ai/settings/keys) | `OPENROUTER_API_KEY` |
| Langfuse | Only for traces | The settings of your Langfuse project | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` |
| Streamlit Community Cloud | No key | You sign in with GitHub | None |
| TuberIA | No | Each visitor brings their own key. The web app ignores `TUBERIA_API_KEY` | Leave `TUBERIA_MCP_URL` and `TUBERIA_API_KEY` out |

**Set a credit limit on the OpenRouter key first.** Every run spends from it, in the demo and on a connected account, and the app has no limit in money.

Never send a key in a message, an issue or a commit. Paste it only into `.env` on your machine or into the secrets box of the host.

## Before you deploy

1. The code is on the `main` branch on GitHub, and its CI checks pass.
2. You sign in to Streamlit with a GitHub account that has administrator rights on the repository.
3. The app starts on your machine:

   ```bash
   uv sync --locked
   DEMO_WITHOUT_CODE=true uv run streamlit run streamlit_app.py
   ```

## Deploy

1. Open [share.streamlit.io](https://share.streamlit.io), sign in and select **Create app**.
2. Answer **Yup, I have an app**.
3. Choose the repository `obezeq/tuberia-agent`, the branch `main` and the file `streamlit_app.py`.
4. In **App URL**, choose a name for the address.
5. Open **Advanced settings** and choose Python **3.12**.
6. In **Secrets**, paste this with your own values:

   ```toml
   OPENROUTER_API_KEY = "..."
   APP_ACCESS_CODE = "first-code, second-code"

   # Only if you want traces
   LANGFUSE_PUBLIC_KEY = "..."
   LANGFUSE_SECRET_KEY = "..."
   LANGFUSE_BASE_URL = "https://cloud.langfuse.com"
   SHARE_TRACES = "false"
   ```

7. Select **Save**, then deploy. The log shows the installation.

Two details matter in the secrets:

- Keep every line at the top level, without a `[section]`. Streamlit passes only top-level values to the app as environment variables.
- Write true and false **in quotes**. Streamlit does not pass a bare `true` or `false` to the environment, so the app would silently use its default.

The host finds `uv.lock` first and installs those versions. Do not add a `requirements.txt`. A push to `main` updates the app.

## The demo and its codes

The demo is the agent on the 12 bundled summaries. `APP_ACCESS_CODE` opens it. Choose long codes and share them privately. They are shared words, not user accounts.

| To | Do this in the app secrets, then reboot the app |
| --- | --- |
| Give each group its own code | Separate the codes with commas: `"class-code, friends-code"` |
| Withdraw one code | Delete it from the list. The others keep working |
| **Close the demo** | Delete the `APP_ACCESS_CODE` line. The page then offers only the connection to a TuberIA account |

A missing or empty code closes the demo. It never opens it. Do not set `DEMO_WITHOUT_CODE` on a public deployment: it is for your own machine.

From the third wrong code, the whole app waits before it reads another one, up to 30 seconds. Ten quiet minutes reset it.

To remove the feature from the code, delete `ui/demo_door.py` with the tests that open the demo, and its import and the `demo_door` line in `streamlit_app.py`.

## Visitors with their own account

A visitor needs no code: a TuberIA key with the permissions `channels:read` and `summaries:read`, on a plan with MCP access, opens their own library. Nothing has to be configured.

With that key nothing in the account can change. A visitor who also wants to follow channels needs `channels:write`, and `summaries:create` to summarize new videos. Each change waits for their **Confirm**. **Changes are off by default**, and the app then only reads accounts. Turn them on with `ACCOUNT_CHANGES = "true"` in the secrets, after trying them once with an account of your own.

- `TUBERIA_MCP_URL` is where the keys of your visitors are sent. Leave it out to use `https://tuberia.app/mcp`.
- While the TuberIA site is a private preview, set `TUBERIA_PREVIEW_KEY` in the secrets. Visitors never see it.
- Their runs are not sent to Langfuse, even when it is configured for the demo.
- New summaries spend the credits of the visitor's TuberIA. The agent itself spends your OpenRouter credit.

**All of this has been tested only against a local server with invented accounts.** Before you announce it, try one real account yourself, in this order:

1. With a read-only key, ask which channels you follow and compare the number with TuberIA.
2. With the same key, confirm a follow. It must be refused, name the permission "Follow and unfollow channels" and change nothing.
3. With a key that can write, follow one channel, press Confirm twice, and look in TuberIA: it must be there once.
4. Summarize one short video that you want, and compare the credits before and after.
5. Delete both keys in TuberIA.

If something changes without Confirm, or the cost is not the one on the page, stop and do not announce it.

## Limits on spending

| Limit | Default | Setting |
| --- | --- | --- |
| Runs in a browser session | 6 | None. It is fixed in the code |
| Runs for each connected key in a day | 10 | `RUNS_PER_ACCOUNT_PER_DAY` |
| Runs of the whole app in a day | 100 | `RUNS_PER_DAY` |

Every request counts as a run, also a list. Confirming a change does not. The limits are counted in memory, so a restart starts them again, and a new session gets 6 new runs. The credit limit on the key is the real protection.

## Public traces

`SHARE_TRACES = "true"` gives every run of the demo a public link. Runs on a connected account have no trace. Anyone with the link can read the whole trace, **including the question**. The page warns people beside the question box. Leave it off unless you need it. To share one run only, use the command line:

```bash
uv run tuberia-agent ask "your question" --share
```

## Check the deployment

Do this in a private browser window, so you see what a visitor sees:

1. The page shows 12 videos and offers two ways in: the demo, with a code, and your own TuberIA.
2. A wrong code is refused.
3. One question ends with a brief, or says clearly why there is none.
4. A time link opens the video at that moment.
5. Approve or reject works once, and the download opens.
6. "Follow @example" in the demo says that it needs an account.
7. If traces are public, the link opens without signing in.

## Wake the app

An app without visitors for [12 hours goes to sleep](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app). Anyone who opens it can select **Yes, get this app back up!**

Before a demonstration, open the app 15 minutes early and run one question. This also downloads the search model (about 220 MB), which may be needed again after a restart.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "This app has no model key" | Check the name `OPENROUTER_API_KEY` in the secrets, then reboot the app |
| The app is over its resource limits | Open **Manage app** and reboot it. If it happens again, add `SEMANTIC_SEARCH = "false"` to the secrets. Search then uses words only and needs much less memory, but it is weak for questions in Spanish |
| The page has no demo | `APP_ACCESS_CODE` is missing or empty. Add it and reboot the app |
| In the demo, results say that search by meaning failed | The model is still downloading. Wait a minute and ask again |
| "The model key of this app was refused or has no credit" | Correct `OPENROUTER_API_KEY` in the secrets, or add credit, and reboot the app. Trying again does not help |
| A run ends without a brief | Read the reason on the page |
| "Your key does not have the permission" | The visitor creates a key with the permission that the page names and connects again |
| "TuberIA gave no clear answer" | The change may have worked. Look in TuberIA before you ask again |
| Earlier briefs are gone | Treat the disk of the host as temporary. Download the briefs you want to keep |

## Fallback: your laptop

If the host does not work, run the app on your machine. `.env` holds the same settings as the secrets above, without needing quotes.

```bash
uv run streamlit run streamlit_app.py --server.port 8501
```

To give others a temporary address, install [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) and run this in a second terminal:

```bash
cloudflared tunnel --url http://localhost:8501
```

It prints a public address that works without an account until you stop it. It has no uptime guarantee and changes every time, so do not hand it in as the link of the project. Set `APP_ACCESS_CODE` here too. The tunnel has not been tried with this app yet: rehearse it before you rely on it.

Without a connection, a scripted replay still shows the interface. It is labelled as a replay and calls no model:

```bash
TUBERIA_UI_SCRIPTED=1 uv run streamlit run streamlit_app.py
```
