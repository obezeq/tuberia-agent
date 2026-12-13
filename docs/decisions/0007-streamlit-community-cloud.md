# 0007. Streamlit Community Cloud for the web app

Status: accepted, 13 December 2026

## Context

The project needs a public page that costs nothing and that one person can maintain. The interface is written in Streamlit. On Hugging Face, Gradio and Docker Spaces [need a paid plan to create](https://huggingface.co/docs/hub/spaces-overview), with an exception for Gradio on ZeroGPU, and Streamlit there needs Docker.

## Decision

Deploy on Streamlit Community Cloud from the `main` branch. Keep a laptop with a temporary tunnel as the fallback.

## Consequences

- No container and no server to maintain. The host installs the versions in `uv.lock`.
- The app [sleeps after 12 hours without traffic](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app), and someone has to wake it up.
- Memory is limited, so the vectors are in the repository, the search model loads once for all sessions, and the app can run with word search only.
- Saved briefs are files on a disk that should be treated as temporary. The page offers a download.
- The app is public, so it needs an access code and a credit limit on the key.
- Apps run in the United States, and that can not be changed.
