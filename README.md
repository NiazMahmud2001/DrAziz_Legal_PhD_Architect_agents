# Dr. Aziz Agents: all his agents at one address, with one login

One web app with **one login** (the device stays logged in for about 6 months, like the email assistant). The first page shows his agents as cards:

| Card | Where | Code in this folder |
|---|---|---|
| **Legal Advisor** | `/legal/` (and `/legal/admin`) | `legal\` (a copy of `1_DR_Aziz_Legal_Agent\legal_adv_code`) |
| **PhD & Digital Identity** | `/phd/` (and `/phd/admin`) | `phd\` (a copy of `0_DR_Aziz_Phd_Agent\PhD_adv_code`) |
| **Architect** | "Coming soon" | later |

He logs in once on the first page. Clicking a card opens that agent already logged in: the hub makes a one-time link that works once, for 60 seconds. An agent that is not logged in sends him back to the hub's login. `/legal/admin` and `/phd/admin` keep their own system-manager login: ONE `ADMIN_USERNAME` / `ADMIN_PASSWORD` for both, never Dr. Aziz's.

## How it runs (one Render service: Starter, 512 MB RAM, $7/month + a 2 GB disk, $0.50/month)

`python run_all.py` starts everything:
- **The hub** (`app.py`) on the public port. It shows the login and the cards, and forwards `/legal/…` and `/phd/…` to the agents.
- **The Legal agent** inside only (127.0.0.1:8101; `AGENT_PORT_BASE` moves 8101/8102, the test uses 8161/8162), with its data in `DATA_DIR\legal`.
- **The PhD agent** inside only (127.0.0.1:8102), with its data in `DATA_DIR\phd`.

If an agent stops, it is started again. If `run_all.py` stops, the agents stop too.

**Memory:** the 3 programs take about 235 MB of the 512 MB (measured). The papers stay in their SQLite files on the
disk, and the meaning-search vectors are copied into `DATA_DIR/<agent>/vectors/*.npy` and read from there (a memory
map), so a bigger library does not need more RAM. Render → the service → **Metrics → Memory**: if it often nears
512 MB, change `plan: starter` to `plan: standard` (2 GB, $25) in `render.yaml`.

The hub makes each agent's one-time-link secret from `SECRET_KEY`, so there is nothing to set by hand. The agents get every setting the hub has (`OPENAI_API_KEY`, `ADMIN_USERNAME` …). A setting for one agent only is written `PHD__NAME` or `LEGAL__NAME`, e.g. `PHD__OPENAI_REASONING_EFFORT=low`.

## Run it on the PC

```
pip install -r requirements.txt
python run_all.py
```

**One `.env` for everything**, next to `run_all.py`. It was made from the agents' own settings:
- Legal's `.env`;
- the PhD agent's defaults;
- the Architect's `.env`, kept as `ARCHITECT__…` for later.

How a setting is written in it:
- **Plain:** a setting both agents use with the same value.
- **`LEGAL__…` / `PHD__…`:** a setting for one agent only. `run_all.py` gives it to that agent without the prefix.

There are no `.env` files inside `legal\` or `phd\`. Still to fill in: `ADMIN_USERNAME` / `ADMIN_PASSWORD` (the `/legal/admin` and `/phd/admin` login). An empty `LEGAL__X` / `PHD__X` line does not wipe the plain `X`.

**On Render:** Environment → **Add from .env** → paste the file **without** its last block ("PC only") and **without** the lines `DATA_DIR=`, `PORT=`, `OPEN_BROWSER=` and `SECRET_KEY=`. On the PC `DATA_DIR` is empty and `PORT` is 8000; on Render, `render.yaml` sets `DATA_DIR=/var/data` (the disk), Render gives the port, and Render made its own `SECRET_KEY`. An empty `DATA_DIR` there would put the data on the temporary disk, which is wiped at every deploy.

Fill `.env`: `HUB_USERNAME` / `HUB_PASSWORD` (his login), `SECRET_KEY` (the `new-secret` line), `APP_USERNAME` / `APP_PASSWORD`, `ADMIN_USERNAME` / `ADMIN_PASSWORD`, `OPENAI_API_KEY`, and for the Legal agent `EMAIL_API_URL` / `EMAIL_API_KEY`. Then open http://127.0.0.1:8000.

To use his databases on the PC:
- **PhD:** `python run_all.py phd copy-db` copies the five databases from `PHD__INGEST_DIR` (`Other Code\data`) into `data\phd\`.
- **Legal:** open http://127.0.0.1:8000/legal/admin and upload `1_DR_Aziz_Legal_Agent\other Code\data\legal.db` (or copy it into `data\legal\` while the app is stopped).

One agent's command with the settings of the one `.env`: `python run_all.py <legal|phd> <command>`, e.g. `python run_all.py phd check`.

**The "PC only" paths** in `.env`:
- `PHD__PHD_FILES_DIR` / `PHD__BOOKS_DIR` and `LEGAL__LEGAL_FILES_DIR`: the page viewer's **"Open the original"** button opens the original PDF / Word file from them. On Render they do not exist, so the button is hidden and only the text is shown.
- `PHD__INGEST_DIR`: only `copy-db` uses it.

## Put it on GitHub and Render

1. Make this folder a **private** GitHub repository. `data\` and `.env` stay out (see `.gitignore`); check with `git status` before the first commit that neither is listed.
   ```
   git init
   git add .
   git commit -m "Dr. Aziz Agents: hub + Legal + PhD in one service"
   git branch -M main
   git remote add origin https://github.com/<you>/<repo>.git
   git push -u origin main
   ```
2. Render → **New → Blueprint** → the repository. `render.yaml` makes **one Starter web service** (512 MB RAM, Singapore) with a **2 GB disk** at `/var/data` and the start command `python run_all.py`. A disk can be made bigger later, never smaller.
3. **Environment:** fill in the empty ones: `HUB_USERNAME`, `HUB_PASSWORD`, `APP_USERNAME`, `APP_PASSWORD`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `OPENAI_API_KEY`, `EMAIL_API_URL`, `EMAIL_API_KEY`. Render makes `SECRET_KEY` itself.
4. **The data, once.** The files are ready in `D:\0_Hotel_BAZ\0_Dr_Aziz_render_upload` (gzipped copies of the two ingest folders' databases; see its `README.txt`). Log in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`:
   - **Legal:** `https://<service>.onrender.com/legal/admin` → **Upload legal.db / .gz** → `legal\legal.db.gz` (7 MB; 272 files, 1,601 readable pages).
   - **PhD:** `https://<service>.onrender.com/phd/admin` → PhD databases → in the rows **phd_files**, **x_posts** and **newspaper**: **Replace whole** → the file of that name in `phd\`. Books and Instagram are still empty: skip them.
   - Later, new PhD material goes the usual way: `phd_ingest.py pack` → **Upload new part**.
5. **Meaning search (vectors), once, on Render:** in each agent, Settings → **Meaning search** → **Check what it costs** → **Build now** (about $0.20 for Legal, $0.05 for PhD: OpenAI embeddings). The vectors are made from the uploaded papers and kept on the disk. `app.db` (chats; the PhD map, themes, links, voice) is not uploaded: those PhD jobs are run again in his chat on Render, and each shows its price first.

## Changing an agent

The agents here are **copies**. The original folders were not changed. From now on, make changes to the agents **in this folder** (`legal\`, `phd\`), because this is the code that goes to Render.

Compared to the originals, the copies have two changes:
- **One login:** `/sso`, `HUB_URL` and `SSO_SECRET`, plus the "← All agents" link. The agents still run on their own without the hub.
- **Relative links in their pages** (`api/…`, `static/…`), so they work both at `/` and under `/legal/` and `/phd/`. Keep new links relative too: `fetch("api/x")`, not `fetch("/api/x")`.

**The Architect later:**
1. Copy its code into `architect\`.
2. Make the same two changes.
3. Add it to `AGENTS` in `run_all.py` (port 8103).
4. Its card turns on by itself.

## Test it (no internet, no cost)

```
python testing\test_combined.py
```

This starts everything for real (temporary data, a fake OpenAI) and runs 36 checks:
- his login, which lasts 180 days;
- the cards;
- the one-time link into each agent, which cannot be used twice;
- the agents' pages and API under `/phd/` and `/legal/`;
- a streamed answer;
- `/phd/admin` with a 3 MB upload;
- `/legal/admin` (the same admin login) with a `legal.db.gz` upload;
- a new device sent to the hub's login;
- the agents stopping with `run_all.py`.

The agents' own tests are in `phd\testing\` and `legal\testing\`.
