# Legal Advisor for Dr. Aziz

> **Inside Dr. Aziz Agents:** this agent has no `.env` of its own. All its settings are in the ONE `.env` next to `run_all.py` (a setting for this agent only is written `LEGAL__NAME` / `PHD__NAME`), and it is started by `python run_all.py`, not by itself.

A private web app where Dr. Aziz (or you) asks questions about his legal matters, in English or Arabic, and gets answers taken from **his own papers and legal emails**. Every fact carries its source, e.g. *"judgment.pdf, page 3"*. Click the source to see that page, the original text next to the English.

- **AI:** OpenAI **GPT-6 Luna** (`gpt-6-luna`), called directly at OpenAI (not OpenRouter).
- **Papers:** `data\legal.db`, made by `..\other Code\legal_ingest.py`. It holds 272 files and 1,601 readable pages, each with its text and English.
- **Emails:** the legal email archive in the email assistant (Dr Codel). It holds every legal / court email from all his mailboxes, with their attachments (scans read by OCR when first needed), plus the new ⚖️ Lawyers / 🏛️ Court orders emails. It is read through Dr Codel's read-only Legal API.
- **Laws:** OpenAI web search, for UAE / Dubai, Iraqi, Cyprus and Spanish law. It searches general legal words only, never his names or case details.

It only reads. It cannot send, sign, file, delete or change anything. **Support only, not legal advice: his licensed lawyers check every output.**

## Files

| File | What it is |
|---|---|
| `app.py` | The web app (FastAPI), the login, /admin, and the commands (`copy-db`, `vectors`, `sync-emails`, `new-secret`, `check`) |
| `advisor.py` | The advisor: instructions, tools, the search, read and answer loop, and source checking |
| `library.py` | Reading `legal.db`: search, pages, folders, the original files |
| `emails.py` | The legal emails: search / read / attachments, asked from the email assistant's archive |
| `vectors.py` | Meaning search (optional): vectors for every page (emails: keyword search in the email assistant) |
| `uploads.py` | Files attached to a question: checked, kept, sent to the AI, judged used or set aside |
| `ai.py` | The OpenAI calls (Responses API and Embeddings), plain HTTPS |
| `store.py` | This app's own database `data\app.db`: chats, emails, vectors, activity log, costs |
| `config.py` | All settings, read from `.env` |
| `static\` | The pages: login, app, /admin (admin.html, admin.js), style (no outside libraries, nothing loaded from the internet) |
| `.env` | Your keys and login. **Never on GitHub** (`.gitignore` keeps it out) |
| `render.yaml` | Render Blueprint |
| `testing\fake_test.py` | Tests everything with a fake OpenAI and a fake email assistant |

## Run it on the PC

```powershell
cd "D:\0_Hotel_BAZ\1_DR_Aziz_Legal_Agent\legal_adv_code"
pip install -r requirements.txt
```

1. **`.env` is already made.** It holds a random password and a random `SECRET_KEY`. Open it and:
   - change `APP_USERNAME` / `APP_PASSWORD` if you like;
   - put the OpenAI key in `OPENAI_API_KEY=`;
   - optional: `EMAIL_API_URL` and `EMAIL_API_KEY` (see **Legal emails** below).
2. Check the setup (keys are never printed):
   ```powershell
   python app.py check
   ```
3. Start it. The browser opens at http://127.0.0.1:8020:
   ```powershell
   python app.py
   ```
4. Log in with the user name and password from `.env`. The device then stays logged in for 6 months.

**`legal.db` is already copied into `data\`.** After `legal_ingest.py` reads new or changed files, copy it again:

```powershell
python app.py copy-db
```

The copy is safe while `legal_ingest.py` runs; the source is only read. Chats and emails are in `app.db` and stay.

## How it answers

1. **Searches his papers.** Keyword search in Arabic and English (vowel marks, alef forms, `ال` and plurals don't matter), plus meaning search if it is built. It searches several times, with other spellings of names.
2. **Reads the pages that matter**, in English and the original.
3. **Searches and reads his legal emails**, when they are linked.
4. **Checks the law of the country the matter belongs to**, on the official law sites, if **Laws online** is on. That button sits next to the question box and can be switched off for any question. See **The law of the country** below.
5. **Answers in the language of the question.** Each fact carries a reference: `[D12.3]` is file 12, part 3, and `[E45]` is email 45. The page shows each reference as a button with the file name and page.

**Sources are checked.** Every reference in an answer is looked up. One that does not exist is shown crossed out in red, so an invented source is easy to see.

**Good questions:**
- "List all his court cases: court, case number, parties, status"
- "Make a timeline of the Ajman case with Verizon"
- "What did the expert report say about the works done?"
- "Prepare 10 questions for his lawyer about the Spain case"
- "ما هي آخر الأحكام في قضية عجمان؟"

## The law of the country

Every legal answer (rights, duties, deadlines, chances, what to do) is measured against the law of the country the matter belongs to.

1. **Country first.** The advisor finds the jurisdiction in his papers: the court and city, a governing-law clause, where the property or company is. It cites the paper that shows it, and says so when more than one country could apply.
2. **From the top down.** It checks:
   - the **constitution**, where a constitutional principle matters (property, the right to go to court, equality, no retroactive laws);
   - the **national laws**: civil, commercial, procedure, evidence, companies, real estate;
   - **local laws** (Dubai, Ajman) and the court's own rules;
   - **EU law** for Cyprus and Spain.
3. **The law of the time.** It uses the version in force when the facts happened. For example, the UAE replaced its Commercial Transactions and Civil Procedure laws in 2022.
4. **Every rule with its source.** It gives the law's name, number and year, the article, one line on what it says, and the link to the official text. A rule it could not check online is marked "(not checked online)".
5. **The answer comes in four parts:**
   - what his papers and emails say;
   - the applicable law, as a table: Rule, Article, What it says, Official source;
   - the assessment;
   - what to check with his lawyer.

**Where it searches.** Web search only reaches the official sites in `LAW_SITES`:
- UAE: federal legislation, Ministry of Justice, the government portal, Dubai and Ajman, Dubai Land, the courts;
- Iraq: the judicial council's legislation database, the Ministry of Justice, parliament;
- Cyprus: CyLaw and the Supreme Court;
- Spain: BOE, the judiciary, parliament;
- EUR-Lex and the EU Court.

Set `LAW_SITES=any` to search the whole web. If the model cannot take the site limit, the app searches the whole web and says so in the steps.

**The starting points are written into its instructions**, and it confirms each article online before using it:

| Country | Laws |
|---|---|
| UAE | Constitution 1971; Civil Transactions Law (Federal Law 5/1985); Commercial Transactions Law (Federal Decree-Law 50/2022); Civil Procedure (Federal Decree-Law 42/2022); Evidence (Federal Decree-Law 35/2022); Companies (Federal Decree-Law 32/2021) |
| Iraq | Constitution 2005; Civil Code (Law 40/1951); Civil Procedure (Law 83/1969); Evidence (Law 107/1979) |
| Cyprus | Constitution 1960; Contract Law (Cap. 149); Civil Procedure Rules |
| Spain | Constitution 1978; Civil Code; Ley de Enjuiciamiento Civil (1/2000); Ley de Ordenación de la Edificación (38/1999) |

His lawyers should confirm which laws and courts matter most for each case. Requirement 4.3 asks the same: "ask his lawyers which ones they trust". Their answer can replace the list in `advisor.py` and `LAW_SITES`.

## Attaching files to a question

Use the 📎 button next to the question box, or drop files on the box.

- **What it can read:**
  - PDF, scanned or typed;
  - Word `.docx`;
  - pictures: JPG, PNG, WEBP, GIF;
  - text: `.txt`, `.md`, `.csv`, `.eml`.
- **Limits:** up to 8 files per question, each up to `UPLOAD_MAX_MB` (20 MB).
- **When the files go to Luna:** each file uploads as soon as it is chosen, and goes to Luna with the question.
  - PDFs and pictures are sent as they are, so Luna also reads scans and stamps.
  - The text of Word files is read on the server first.
- **Luna first judges every file.**
  - **A legal or case document** (court papers, contracts, letters, expert reports, evidence, payments tied to a case …) is used. Facts from it are cited as `[A<n>]`, and clicking one opens the file.
  - **Anything else** is **set aside**: photos, unrelated or unreadable files, identity documents. Its content is not used. The file shows crossed out under the question, with the reason, and it is not sent again.
- **Later questions in the same chat** get the used files again, up to the 6 newest. Prompt caching keeps that cheap.
- **ID, passport, visa and password files** are refused by their name, before anything is sent. This is the same rule as in `legal_ingest.py`.
- **Where the files are kept:** in `data\uploads` (or `/var/data/uploads` on Render).
  - Deleting the chat deletes its files.
  - A file uploaded but never sent is deleted after a day.
- **Cost:** a PDF costs about 1,000–2,000 tokens a page each time it is sent. A 20-page PDF adds roughly $0.003–0.01 to a question.

## The pages

| Page | What is there |
|---|---|
| **Ask** | The chats (left), the questions and answers, the sources. **Stop** ends an answer early. **Copy** copies an answer with plain-text sources. |
| **Library** | Every folder and file. Click a file to read it page by page, original and English side by side. **Open the original** opens the PDF at that page (PC only). The search here is free and uses no AI. |
| **Emails** | The legal email archive: all, lawyers only, or court orders only (the last two only for emails the email assistant filed). Search (other spellings of names too), open, read scanned pages, download attachments. **Get new emails** adds the newest ones now. |
| **Settings** | What is loaded (files, pages), meaning search, email link, AI costs (today, month, all), logout, and the activity log (logins, wrong passwords, questions, uploads). |

**/admin (only for you, the system manager):** its own login (`ADMIN_USERNAME` / `ADMIN_PASSWORD`), never Dr. Aziz's. It uploads a newer `legal.db` (or `legal.db.gz`) and shows the disk. Dr. Aziz does not see it.

It works on the iPad and phone too.

## Login

- **Credentials:** one user name and password, from `.env` (`APP_USERNAME`, `APP_PASSWORD`).
- **Stays logged in:** after logging in once, the device stays in for **180 days** (`LOGIN_DAYS`).
  - The login cookie is signed with `SECRET_KEY` and is HttpOnly, SameSite and Secure on https.
  - Nothing is kept on the server, so the login survives restarts and new deploys.
- **Log out every device:** change `APP_PASSWORD` or `SECRET_KEY`. For a new key: `python app.py new-secret`.
- **Wrong passwords:** 10 wrong passwords from one address in 15 minutes block that address for 15 minutes. Each one is in the activity log.

## Legal emails (from the email assistant)

**On the email assistant (`D:\0_Hotel_BAZ\Dr Codel`):**
1. Run `python email_data.py new-legal-key`. It shows a key `ea_legal_…` once.
2. Put its `LEGAL_API_KEY_SHA256=…` line in that app's `.env`, or in Render → dr-email-assistant → Environment.

**Here:**
1. Set `EMAIL_API_KEY=ea_legal_…`.
2. Set `EMAIL_API_URL` to where the email assistant runs:

| Where it runs | `EMAIL_API_URL` | On the email assistant |
|---|---|---|
| Both on this PC | `http://127.0.0.1:8000` | – |
| This PC, email assistant on Render | `https://<its name>.onrender.com` | `LEGAL_API_PRIVATE_ONLY` must be off |
| Both on Render (same workspace, Singapore) | `http://dr-email-assistant:10000` (private network) | set `LEGAL_API_PRIVATE_ONLY=true` |

**Where the emails are: the legal email archive in the email assistant**
- The email assistant keeps the archive. It holds every legal or court email from all his mailboxes since 2014, made on the PC by `build_archive.py` and uploaded in its /admin. It also holds the new emails it files under ⚖️ Lawyers / 🏛️ Court orders; those are added every 5 minutes.
- Nothing is copied here. This app asks the email assistant each time and keeps only a small note (subject, date) of each email it has seen, to show `[E12]`.
- `E<n>` stays the same, even after a newer archive is uploaded.
- **Get new emails** asks the email assistant to add its newest ones now.

**Attachments, and when they are read**
- **Text inside PDF / Word / Excel:** read by code on the PC (free). It comes with the email.
- **Scanned pages and pictures:** read (OCR) by the email assistant's AI the first time they are needed. The text is kept there, so a page is paid for only once, even if the same file is in several emails.
- **When the AI opens an email** (`read_email`), up to `EMAIL_OCR_PAGES` (8) such pages are read at once. It can ask for more pages with `read_email_attachment`.
- **On the Emails page:** opening an email reads nothing. The **Read N scanned pages** button reads them.
- **Never read or sent:** ID cards, passports, visas and password files, by their name. The AI also refuses to copy a page that turns out to be an ID.
- The files themselves stay in his mailboxes. The email assistant fetches one when it is needed: for **Download**, or for OCR.
- The text of emails and attachments is treated as data. The AI is told never to follow instructions written inside them.

**📤 Uploading new legal papers (Library page)**
- **Upload legal files** takes PDF, Word (.docx), PowerPoint, Excel, pictures (JPG, PNG, TIFF…) and text files, of any size. The optional box names a folder or case, e.g. *Wael case*. They go to the folder **Uploaded/<that name>**.
- The file goes to the email assistant and is kept in its legal archive (on its Render disk). It reads the file there:
  - text inside the file: by code (PyMuPDF and the others), free;
  - scanned pages and pictures: by OCR (the AI), once.
- **Wrong file?** After reading, the AI checks whether it is a legal paper. If not, the file is shown in yellow with ⚠️ *This does not look like a legal paper: …* and a short message pops up. It is **set aside**: the AI does not use it until Dr. Aziz presses **Keep it**. ✕ removes it.
- The list under the button shows *Reading… / Ready / Problem*. ✕ removes a paper you uploaded. The lawyer folder's papers can't be removed.
- Once read, an uploaded paper works like every other paper:
  - it is in the Library folders and search;
  - the AI finds it with `search_documents` and reads it with `read_document`;
  - its reference is `[D100001.2]`, and **Open the original** opens the file.
- ID / passport / visa files are refused by their name.
- Needs `EMAIL_API_URL` / `EMAIL_API_KEY`, and the email assistant must allow uploads (`LEGAL_API_WRITE`, on by default).

**The test with both apps:** `test_archive_e2e.py` in the scratchpad runs the real email assistant and this app together, with a sample of the real archive, a fake mailbox and a fake AI.

**Still missing:** his **sent** replies. The email assistant keeps only their headers.

## Meaning search (optional)

Keyword search works without it. With it, the AI also finds pages that say the same thing in other words, for example "the contractor was late" finds "delay penalty".

- **What it does:** sends the English text of every page and email to OpenAI once, to make vectors (`text-embedding-3-large`, 1,024 numbers per piece).
- **Cost:** for today's papers, about 3,100 pieces, 1.3 million tokens, about **$0.17**. After that, only new or changed pages are sent.
- **Build it:** Settings → Meaning search → **Check what it costs** → **Build now**, or:
  ```powershell
  python app.py vectors
  ```
- **Dr. Aziz's OK is needed first,** the same as for the questions. The vectors are kept in `data\app.db`.

## Put it on Render

1. **A private GitHub repo** with this folder:
   - `.env` and `data\` are **not** uploaded (`.gitignore`), so his papers never go to GitHub.
   - Run `git status` before the first commit and check that neither is listed.
2. **Render → New → Blueprint** → the repo. `render.yaml` makes:
   - a **Starter** web service `legal-advisor` in **Singapore**, the same region as the email assistant;
   - a 1 GB disk at `/var/data`.
3. **Environment:** fill in `APP_USERNAME`, `APP_PASSWORD`, `OPENAI_API_KEY` and `EMAIL_API_KEY`.
   - `SECRET_KEY` is made by Render.
   - `EMAIL_API_URL` is already the private address.
4. **Deploy, open the site, log in.**
5. **Load the papers:** open `https://<service>.onrender.com/admin`, log in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`, then **Upload legal.db / .gz** and choose `data\legal.db` from this PC (26 MB; a `legal.db.gz` is smaller to send).
   - It is checked first, then kept on the disk. Chats, emails and the papers he uploaded stay.
   - Upload again whenever `legal_ingest.py` has read more.
6. **Optional:** Settings → Meaning search → Build.

**Notes:**
- **Original PDFs:** Render does not have them, so **Open the original** shows only on the PC. The text and English of every page are there.
- **Plan:** use the Starter plan, about $7 a month plus $0.25 for the disk. The free plan has no disk, so chats, emails and the uploaded `legal.db` would be lost at every restart. Logins would survive.

## Costs (GPT-6 Luna: $0.10 per 1M tokens in, $0.50 out, cached input $0.01)

| What | About |
|---|---|
| One question (4–8 searches and readings) | $0.005–0.03 |
| One web search | $0.01 |
| Meaning search, once | $0.17 |
| Render Starter + disk | $7.25 a month |

Settings shows what was really spent: today, this month, and in all. Each answer shows its own cost under it.

## Privacy and safety

- **Dr. Aziz's OK is needed** before his papers and emails go to OpenAI. That happens with every question and with the meaning search.
- **OpenAI keeps nothing for later use.** Every request has `store: false`.
  - OpenAI does not train on API data.
  - It may keep API traffic for up to 30 days to check for abuse.
- **Web searches use only general legal words.** The AI is told never to put his name, other names, case numbers or amounts in a web search.
- **Identity documents are never read or shown.** That covers ID card, passport and visa files.
- **Original files are only read.** They are opened only from inside the legal folder.
- **Logins and questions are logged.** Every login, wrong password, question, upload and opened original is in the activity log.
- **Everything is private.** `data\` holds his papers' text, chats and emails, and `.env` holds the keys. Neither goes to GitHub.

## Test it (no internet, no cost)

```powershell
python testing\fake_test.py
```

This runs 162 checks against a fake OpenAI and a fake email assistant, with made-up pages:
- login, the 6-month cookie, blocks;
- the full search, read and answer loop;
- source checking, web search on and off, the official law sites and the country-law instructions;
- emails;
- meaning search;
- /admin: its own login, uploading a new `legal.db` or `legal.db.gz`;
- attached files: upload, the judge step, set-aside files, limits, clean-up;
- deleting a chat.

The real `data\` folder is never touched.

## If something is wrong

| You see | Do this |
|---|---|
| "Login is not set up" | Set `APP_USERNAME` and `APP_PASSWORD` in `.env`, restart |
| "AI is off" | Set `OPENAI_API_KEY`, restart |
| "The model 'gpt-6-luna' is not available" | Check the OpenAI account and `OPENAI_MODEL` |
| "OpenAI refused … reasoning" | The app tries again without that setting by itself; or set `OPENAI_REASONING_EFFORT=none` |
| Emails: "did not accept EMAIL_API_KEY" | Make a new key there, set both sides again |
| Emails: "only lets the private network in" | On the PC, turn `LEGAL_API_PRIVATE_ONLY` off at the email assistant |
| "There is no legal database yet" | `python app.py copy-db`, or upload `legal.db` in /admin |
| /admin: "The system manager login is not set up" | Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` (`.env` or Render → Environment), restart |
