# PhD Advisor for Dr. Aziz: his PhD agent and his digital identity

> **Inside Dr. Aziz Agents:** this agent has no `.env` of its own. All its settings are in the ONE `.env` next to `run_all.py` (a setting for this agent only is written `LEGAL__NAME` / `PHD__NAME`), and it is started by `python run_all.py`, not by itself.

A private web app where Dr. Aziz asks questions about **his PhD files, his books, his newspaper articles, his X posts and his Instagram captions**, in English or Arabic. Its answers come from those texts, and every fact carries its source, e.g. *"methodology.docx, part 3"*. Click the source to see that page, with the original text next to the English.

It serves his aim: to lecture at the diplomatic academy and politics research centres on protecting a country's reputation:
1. by defending it against attacks, at home and abroad;
2. by marketing the country (nation branding) across the five continents.

On top of answering questions, it does four things:
- **His themes.** The AI reads all his material and proposes themes. He changes them in the chat, and every version is kept.
- **His work.** Lectures with slides and speaker notes, courses, research briefs, reviews, drafts and knowledge cards, kept on his **Work** page and downloaded as Word, PowerPoint or Markdown.
- **🔬 Research.** A research mode: the AI plans, searches his papers, books and the web in many steps, and writes a research brief with its sources.
- **Files he attaches.** PDF, Word, PowerPoint, Excel, pictures and text: the AI reads them (long ones part by part) and does what he asks with them.
- **Links.** It links each of his articles and posts to his PhD pages.
- **His voice.** It writes drafts in his voice (digital identity). Nothing is ever published.
- **His own guide.** The guide Dr. Aziz wrote himself (his "constitution") goes with every question and comes first for his voice.
- **Book cards.** For each book: its real name and reference, a summary (about 25 %), what in it matches him, key points with pages to cite, and the knowledge card of his guide. Made here by the AI (Themes → 5. Book cards); the PC tool `..\Other Code\book_cards.py` can make them too.

Setup:
- **AI:** OpenAI GPT-6 Luna. Web search is only for public knowledge; his own texts and names are never searched.
- **Databases:** five come from the PC (`..\Other Code\phd_ingest.py`, one per source). Papers uploaded in the app go to `papers.db`. Themes, lectures, chats and costs are in `app.db`.
- **Later:** one combined app (Legal, Architect, PhD). This app becomes its PhD page.

## Files

| File | What it does |
|---|---|
| `app.py` | The web app (FastAPI), both logins (Dr. Aziz and the system manager), and the commands |
| `advisor.py` | The AI: the prompt, its tools (search / read / list; map, themes, versions, jobs, his work, book cards, his voice, links, long attachments), 🔬 Research mode, the citations |
| `themes.py` | The map, his theme tree and its versions, tagging, links articles → PhD, his voice profile, his guide, the jobs, his work (Work page) |
| `bookcards.py` | Book cards made here by the AI (job 5): name + reference, 25 % summary, what matches him, key points with pages, knowledge card |
| `works.py` | His work as Word (.docx), PowerPoint (.pptx, with speaker notes) or Markdown; Arabic right to left |
| `library.py` | Reads the six databases: search, pages, citations, originals; `/admin` replace / merge a new part / download |
| `papers.py` | Upload in the Library: keeps the file and reads it (text by code, scans by OCR), then checks it is research material |
| `reader.py` | How a file is read without AI (PDF text layer + pictures on text pages, Word, PowerPoint, Excel, text) |
| `uploads.py` | Files attached to ONE question (not kept for good): PDF, Word, PowerPoint, Excel, pictures, text; long ones read in parts |
| `vectors.py` | Meaning search (optional) |
| `store.py` | `data\app.db`: chats, themes, lectures, activity log, costs, vectors |
| `ai.py`, `config.py` | OpenAI calls, and the settings from `.env` |
| `static\` | The page (`index.html`, `app.js`), the login page and `/admin` (`admin.html`, `admin.js`) |
| `testing\fake_test.py` | Tests everything with a fake OpenAI and the real PhD files database (130 checks, no cost) |

## The databases

| Database | From | File ids |
|---|---|---|
| `phd_files.db` | his PhD files (`Dr Sister sent File`) | 1 – 99,999 |
| `papers.db` | papers uploaded in this app (Library) | 100,001 – 199,999 |
| `books.db` | scanned books (`Book_scan_pdf`) | 200,001 – 299,999 |
| `newspaper.db` | his newspaper articles | 300,001 – 399,999 |
| `x_posts.db` | his X posts | 400,001 – 1,399,999 |
| `instagram.db` | his Instagram captions | 1,400,001 – 2,399,999 |

Every source has its own id range, so a reference like `[D400123.1]` always points at one file. A server that still has the old single `phd.db` takes it over as `phd_files.db` at start.

## Run it on the PC

1. On the PC, build the databases (see `..\Other Code\README.md`):
   ```
   cd "..\Other Code"
   python phd_ingest.py plan
   python phd_ingest.py run
   ```
2. Here:
   ```
   pip install -r requirements.txt
   copy .env.example .env
   python app.py new-secret
   python app.py copy-db
   python app.py check
   python app.py
   ```
   - Put the `new-secret` line in `.env`.
   - Also fill in `.env`: `APP_USERNAME`, `APP_PASSWORD`, `OPENAI_API_KEY`, and for /admin `ADMIN_USERNAME` and `ADMIN_PASSWORD`.
   - `LOGIN_REQUIRED=false` turns Dr. Aziz's login off (on this PC, or behind a combined app that logs in). Keep it `true` on Render: otherwise anyone with the link reads his papers and spends the AI money. /admin always keeps its own login.
   - `copy-db` copies all five from `..\Other Code\data`.
3. Open http://127.0.0.1:8030. The system manager page is http://127.0.0.1:8030/admin.

## The pages

| Page | What is there |
|---|---|
| **Ask** | Questions, with past chats on the left, and examples to start from. 📎 attaches files to one question only. **🔬 Research** makes it a research brief (more steps). **Web** turns web search on or off. |
| **Library** | The folders of all sources and a free keyword search. **Upload files**: choose PhD file or Book, and a folder if you like. Every page opens with the English next to the original. Articles and posts show where they were published, and the PhD pages closest to them. |
| **Themes** | His theme tree (current version) with the number of pages per theme. Click a theme to see its pages. Buttons ask the AI to propose themes, plan a lecture, or draft a post in his voice. Below that: the five "getting ready" jobs (5 = book cards) (each shows its cost first), **his own guide** (upload, show, turn off, earlier versions), his AI-made voice profile, and the theme versions (bring back an old one). |
| **Work** | What he kept: lectures (with their slides), courses, research briefs, reviews, drafts, knowledge cards. Download as Word, PowerPoint or Markdown, work on them with the AI, delete. Below: the **book cards** (each book's real name; open, download as Word). |
| **Settings** | What is loaded, meaning search, AI costs, the activity log. |
| **/admin** | Disk space, and **PhD databases**: one row per database with Upload new part / Replace whole, and Download everything (.zip). Its own login. |

## His themes: built with him in the chat

1. **Themes → 1. The map → Start** (it shows the cost first). Every page, article and post gets a 1–2 sentence summary. Later runs only summarise what is new.
2. **Ask the AI to propose his themes.** It reads the map across all sources and proposes a tree (Ansana and his two aims stay central).
3. **He changes it in plain words**, e.g. "merge 1 and 2", "make Africa its own theme", "put Ansana first". The AI saves each change as a new version. Old versions stay and can be brought back.
4. **2. Tag the pages** (after a new version, with his OK): every page gets its themes, and the tree shows the counts.
5. **3. Link articles to the PhD:** each article and post gets its closest PhD and book pages (shown in the viewer, and used by the AI).
6. **4. His voice:** a style profile from his own articles and posts. Drafts in his name use it, and are always marked DRAFT.

## His own guide (Themes → His own guide)

Dr. Aziz wrote a guide for his AI himself: "DR. AZIZ AI – Intellectual, Strategic and Editorial Constitution" (`..\Dr Aziz Personalized doc.pdf`, 7 pages, about 3,100 words). Upload it once on the Themes page (PDF, Word or text):
- It goes with **every question**, after the app's own rules (cite his papers, never invent, never publish, ask before a paid job). The running header of each PDF page is taken out.
- It comes **first for his voice**: where the AI-made style profile (job 4) says something else, his guide wins. Job 4 is made with the guide and says where his published texts differ from it.
- A new upload is a new version. Every version is kept: **Use this one** brings an earlier one back, **Turn it off** stops it (the versions stay).
- At most `GUIDE_MAX_CHARS` characters (80,000 by default), because it is sent with every question; his guide is about 23,000. A scanned PDF has no text: upload the Word or text version.

## His PhD foundation (from Dr. Aziz, 12 Dec 2026)

The AI is told the foundation of his PhD in his own words: a country's reputation is protected in every field (the economy, security, society and social media, politics); in two totally different ways that are never mixed: **defending** it when it is attacked, and **marketing** it when it has something new; inside and outside the country, regionally and internationally. Every PhD module runs through this frame. When he asks it to check material others made for him (summaries, slides), it says where the material follows the frame, mixes defending with marketing, or leaves a field out.

## Book cards (Themes → 5. Book cards)

Dr. Aziz asked for three things for each book (voice note, 12 Dec 2026): its name with a summary of about a quarter of it; what in it matches him (to know by heart); and the key points with their reference, to cite in his articles.
- **Where the books come from:** the Books database (`/admin` → PhD databases → Books: the OCR text files `bookN.txt` from the PC, made into a new part by `phd_ingest.py`), or books uploaded in the Library as **Book**.
- **What the AI makes, book by book:** the real title, author, year and reference (from its first and last pages); a summary of each part of the book (25 % of its words, asked again when it is too short or too long); what matches him and his PhD (defending / marketing, the fields, inside / outside); key points with the book's own words, the printed page and the PDF page, and where it is in the library `[D..]` (a quote that is not really in the text is taken out); the knowledge card of his guide (section 17).
- **Kept** in `app.db` (`book_cards`), so a new upload of the books does not lose them. A book whose text changed is made again (unchanged parts are reused). Press **Check what it costs**, then **Start**: only the books without a card are done. One run stops at `BOOK_CARD_MAX_USD`.
- **Used everywhere:** the Library, search results and an answer's sources show the book's real name next to `book2.txt`; the AI reads a card with its `book_cards` tool before it uses a book; the **Work** page lists the cards (open, Word, Markdown).
- Settings: `BOOK_CARD_SHARE` (25), `BOOK_CARD_CHUNK_WORDS` (6000), `BOOK_CARD_WORKERS` (3), `BOOK_CARD_LANGUAGE` (`book` = each book's language), `BOOK_CARD_EFFORT` (low), `BOOK_CARD_MAX_USD` (10).

## His work (Work page)

He asks in the chat, e.g. "plan a 45-minute lecture with slides", "design a 6-week course", "review the attached summary against my PhD frame". When he likes it he says "save it": the AI saves it with `save_work` (lecture, course, research, review, article, posts, speech, knowledge card, summary, other). A lecture, course or speech can have slides (a title, short points and speaker notes). Download as **Word** (Arabic right to left), **PowerPoint** (one slide each, speaker notes under each slide) or **Markdown**. "Work on it with the AI" opens a chat about it; the AI reads it with `my_work` and saves the new version over it.

## 🔬 Research mode

The **🔬 Research** button next to **Web** (it turns the web on too): the AI first splits the question into sub-questions, then searches his papers (English and Arabic), the book cards and the web, reads the pages that matter, and writes a research brief: the direct answer, findings with sources, what his papers say vs the wider literature vs its own analysis, gaps, what to read next, and the link to his PhD frame. It may take up to `RESEARCH_MAX_TOOL_ROUNDS` (30) steps instead of 12, so it costs a little more. It then offers to keep the brief on the Work page.

## Files attached to a question (📎)

PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), pictures and text files, up to 8 with one question. PowerPoint, Excel, Word and text files, and PDFs that have text, go to the AI as text (a PDF page by page); scanned PDFs and pictures go as they are. A long file sends its first `ATTACH_INLINE_CHARS` (60,000) letters with the question; the AI reads the other parts (or finds words in it) with `read_attachment`, so a 120-page summary can be checked in full. The AI first says whether each file is research material; a file set aside is not used.

## Uploading a paper (Library → Upload files)

- **Size:** any. The file goes straight to the disk.
- **Formats:** PDF, Word (.docx), PowerPoint (.pptx), Excel, pictures and text files. Save old .doc / .ppt files as .docx / .pptx first.
- **How it is read** (in the background):
  - Text inside the file is taken by code, free.
  - Scanned pages and pictures are read by the AI, including the pictures on PDF pages that also have text.
  - PhD papers get English; books keep their own language only.
- **Wrong file:** if it is not research material, it is set aside until Dr. Aziz presses **Keep it**.
- **Same file twice:** a file that is already in the library is refused, and the app says where it already is.
- **Never sent:** ID, passport, visa and password files are refused by their name.

## Put it on Render (later: inside the combined app)

1. Put this folder on GitHub (`data\` and `.env` stay out: see `.gitignore`).
2. Render → **New → Blueprint** → the repository. `render.yaml` makes a **Starter** web service `phd-advisor` in Singapore, with a **3 GB disk** at `/var/data`.
3. Environment: `APP_USERNAME`, `APP_PASSWORD`, `OPENAI_API_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`. Render makes `SECRET_KEY` itself.
4. **The first time:** on the PC run `python phd_ingest.py pack`. Then in `/admin` → PhD databases, use **Upload new part** for each file in `Other Code\data\to_upload`. With nothing on the server yet, a new part is the whole database.
5. **Every time after:**
   1. In `/admin`, **Download everything** into `..\downloaded_database`.
   2. On the PC: `pull`, `run`, `pack`.
   3. **Upload new part** in each row. Only new books, posts and articles go up.

## Costs (GPT-6 Luna: $0.10 per 1M tokens in, $0.50 out)

- **A question:** usually well under 1 cent.
- **An uploaded scan:** about $0.002 per page; a whole Arabic book of 300 pages is about $0.60.
- **The map:** about $0.05 for 300 pages. Tagging and links cost even less. The voice profile costs a few cents.
- **Book cards:** about $0.04–0.10 a book of 200–500 pages (the five books OCR'd by 12 Dec: about $0.40 together). A 🔬 research question: a few cents.
- Each job shows its cost first. Real costs are on the Settings page.

## Privacy

- Data sent to OpenAI is not stored by them for training (`store=false` on every request).
- Each question sends only the pages it needs.
- `data\` (his papers, chats, uploads) and `.env` (keys) never go to GitHub.
- Nothing is ever published or posted: drafts in his voice are text for him to edit.

## Test it (no internet, no cost)

```
python testing\fake_test.py
```

This needs `..\Other Code\data\phd_files.db` (or the old `phd.db`). It runs 130 checks against a fake OpenAI:
- login, search, pages and originals;
- uploads (a scan, Arabic Word, a book page, a wrong file, an ID, a duplicate);
- a question with citations;
- `/admin`: Replace whole, the .zip download, the five rows;
- the map, saving and restoring theme versions, tagging, X posts merged as a new part, links from a post to PhD pages, his voice, lectures (save, download, delete);
- his work: save with slides, Word / PowerPoint / Markdown downloads (Arabic right to left), a new version, my_work;
- 🔬 Research mode; attachments: PowerPoint, Excel, a PDF with text (page by page), a scan, a long file read in parts;
- book cards made by the fake AI from a book text: the real name, reference, printed + PDF pages, a made-up quote taken out, a summary of the wrong length asked again, the name in search / Library / sources, Word download, nothing done twice;
- his PhD foundation and the book-card rule in the instructions; his own guide (a PDF without its running header, wrong files refused, in every question, the voice profile made with it, new version, turn off, use an earlier one);
- going on after a restart.
