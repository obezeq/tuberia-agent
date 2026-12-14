# Deployment

The web app runs on [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud), which is free and needs no container. A laptop is the fallback.

**Status on 13 December 2026:** not deployed yet. The steps follow the host's documentation, and the app was started locally. Correct this page after the first deployment.

## Keys you need

| Service | Needed? | Where it comes from | Setting |
| --- | --- | --- | --- |
| OpenRouter | Yes | [Keys page](https://openrouter.ai/settings/keys) | `OPENROUTER_API_KEY` |
| Langfuse | Only for traces | The settings of your Langfuse project | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` |
| Streamlit Community Cloud | No key | You sign in with GitHub | |
| TuberIA | No | The app uses the snapshot | Leave `TUBERIA_MCP_URL` and `TUBERIA_API_KEY` out |

**Set a credit limit on the OpenRouter key first.** Every visitor with the access code spends from it, and the app has no limit in money.

Never send a key in a message, an issue or a commit. Paste it only into `.env` on your machine or into the secrets box of the host.

## Before you deploy

1. The code is on the `main` branch on GitHub, and its CI checks pass.
2. You sign in to Streamlit with a GitHub account that has administrator rights on the repository.
3. The app starts on your machine:

   ```bash
   uv sync --locked
   uv run streamlit run streamlit_app.py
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
   APP_ACCESS_CODE = "..."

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

## Access code

With `APP_ACCESS_CODE` set, people must type it before they can run the agent or review a brief. **Without it, anyone who finds the address can spend your credit.** Choose a long code and share it privately. It is one code for everybody, not a user account. To change it, edit the secret in the app settings and reboot the app.

Each browser session gets 3 runs. A new session starts again, so the credit limit on the key is the real protection.

## Public traces

`SHARE_TRACES = "true"` gives every run a public link. Anyone with the link can read the whole trace, **including the question**. The page warns people beside the question box. Leave it off unless you need it. To share one run only, use the command line:

```bash
uv run tuberia-agent ask "your question" --share
```

## Check the deployment

Do this in a private browser window, so you see what a visitor sees:

1. The page shows 12 videos and asks for the code.
2. A wrong code is refused.
3. One question ends with a brief, or says clearly why there is none.
4. A time link opens the video at that moment.
5. Approve or reject works once, and the download opens.
6. If traces are public, the link opens without signing in.

## Wake the app

An app without visitors for [12 hours goes to sleep](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app). Anyone who opens it can select **Yes, get this app back up!**

Before a demonstration, open the app 15 minutes early and run one question. This also downloads the search model (about 220 MB), which may be needed again after a restart.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "This app has no model key" | Check the name `OPENROUTER_API_KEY` in the secrets, then reboot the app |
| The app is over its resource limits | Open **Manage app** and reboot it. If it happens again, add `SEMANTIC_SEARCH = "false"` to the secrets. Search then uses words only and needs much less memory, but it is weak for questions in Spanish |
| Results say that search by meaning failed | The model is still downloading. Wait a minute and ask again |
| A run ends without a brief | Read the reason on the page. If the key has no credit left, every run stops early |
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
