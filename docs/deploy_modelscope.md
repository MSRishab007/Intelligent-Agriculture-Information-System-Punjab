# Deploying on a ModelScope Docker Studio (free CPU)

Runs the website and SmolLM3-3B with the PAU QLoRA adapter in one container on ModelScope's free
CPU (2 vCPU, 16 GB RAM). Render keeps using the root `Dockerfile`; ModelScope uses `Dockerfile.modelscope`.

## One-time setup
1. Bind an Alibaba Cloud account and finish real-name verification (Docker Studios require it).
2. Create a Studio: SDK **docker**, resources **Free CPU**. Note its address, e.g. `your-name/agriagent-punjab`.
3. Create an access token: your profile -> **Access Token**.
4. Install Git LFS if `git lfs version` fails (https://git-lfs.com).

## Deploy (and every later update)
```powershell
cd <this repo>
.\scripts\push_to_modelscope.ps1 -Studio "your-name/agriagent-punjab" -Token "<token>"
```
Then open the Studio -> **Settings** -> **Launch** -> **View Logs**.

## What to expect
- Build: about 15-25 minutes (PyTorch, Python packages, the web app).
- First start: the site opens quickly; SmolLM3 (~6 GB) downloads to `/mnt/workspace` in the background
  and is kept across restarts. Logs show `[llm] model ready` when answers can be generated.
- Speed: CPU only, so a written answer takes roughly 1-3 minutes; the quoted sources appear at once.

## Settings (Studio -> Settings -> Environment variables, no rebuild needed)
| Variable | Default | Change it to |
|---|---|---|
| `AGRI_LLM_ADAPTER` | adapter folder | empty to use plain SmolLM3 (the adapter was trained for JSON extraction, so chat answers can come out as JSON) |
| `AGRI_LLM_MAX_TOKENS` | `200` | lower for faster, shorter answers |
| `AGRI_MODELSCOPE_ID` | (same as `AGRI_LLM_MODEL`) | the ModelScope id of SmolLM3 if the logs say the download failed |
| `AGRI_LLM` | `local` | `openai` + `AGRI_LLM_URL`/`AGRI_LLM_MODEL`/`AGRI_LLM_API_KEY` to use a hosted API instead |
