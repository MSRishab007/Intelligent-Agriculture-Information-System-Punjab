# Deploying on a ModelScope Docker Studio (free CPU)

Live: <https://besthospital-punjab.ms.fun/>

Runs the website and SmolLM3-3B with the PAU QLoRA adapter in one container on ModelScope's free
CPU (2 vCPU, 16 GB RAM, Python 3.10). Render keeps using the root `Dockerfile`; ModelScope uses
`Dockerfile.modelscope`.

## One-time setup
1. Bind an Alibaba Cloud account and finish real-name verification (Docker Studios require it).
2. Create a Studio: SDK **docker**, resources **Free CPU**, listening port **7860**. Note its address,
   e.g. `your-name/agriagent-punjab`, and which site it is on (modelscope.ai or modelscope.cn).
3. Create an access token: your profile -> **Access Token**.
4. Install Git LFS if `git lfs version` fails (https://git-lfs.com).

## Deploy (and every later update)
```powershell
cd <this repo>
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scripts\push_to_modelscope.ps1 -Studio "your-name/agriagent-punjab" -Token "<token>" -Domain www.modelscope.ai
```
Then open the Studio -> **Settings** -> **Launch** -> **View Logs**. The build log's Dockerfile must start with
`FROM modelscope-registry...`; if it starts with `FROM node:`, the Studio still has the Render Dockerfile.

Alternatively, upload changed files in the Studio's **Files** tab. The Studio's `Dockerfile` must be the
contents of `Dockerfile.modelscope`.

## What to expect
- Build: about 15-25 minutes (CPU-only PyTorch, Python packages, the web app).
- Start: the site opens at once. In the runtime log:
  - `[punjab] ... is a Git LFS pointer; downloading the dump ...` then `downloaded the dump (9.1 MB)`: the
    Studio received an LFS pointer, so the database is rebuilt from this repo's copy on GitHub.
  - `[llm] downloading the adapter weights ...`: the same for the QLoRA adapter.
  - `[llm] model ready`: written answers are available. Until then the page says the model is still loading.
- Speed: CPU only, so a written answer takes a minute or more; the page says so and shows a timer.

## Settings (Studio -> Settings -> Variables; no rebuild needed)
| Variable | Default | Change it to |
|---|---|---|
| `AGRI_MODEL_SOURCE` | `hf` | `modelscope` to download SmolLM3 from ModelScope (slower from Singapore) |
| `AGRI_LLM_ADAPTER` | adapter folder | empty to use plain SmolLM3 (the adapter was trained for JSON extraction) |
| `AGRI_LLM_MAX_TOKENS` | `200` | lower for faster, shorter answers |
| `AGRI_LLM` | `local` | `openai` + `AGRI_LLM_URL`/`AGRI_LLM_MODEL`/`AGRI_LLM_API_KEY` to use a hosted API |
| `AGRI_FRAME_ANCESTORS` | ModelScope sites | the sites allowed to show the app in a frame |

## Problems we hit, and their fixes
| Symptom | Cause | Fix in the code |
|---|---|---|
| Page blank, log says port 8000 | Studio built the Render `Dockerfile` | Studio `Dockerfile` = `Dockerfile.modelscope` (port 7860) |
| "refused to connect" inside the Studio page | `X-Frame-Options: DENY` | `AGRI_FRAME_ANCESTORS` allows ModelScope to frame the app |
| "could not reach its data service" | App folder read-only; dump was an LFS pointer | Database built in the temp folder; dump downloaded from GitHub |
| "f-string expression part cannot include a backslash" | Python 3.10 | Rewritten without backslashes inside f-strings |
| "network error" while writing | Gateway closes silent connections | Keep-alive every 15 s while the model works |
| Build timeout installing torch | GPU build of PyTorch (2+ GB) | CPU-only PyTorch with `--no-deps` |
