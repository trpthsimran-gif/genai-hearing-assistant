# GenAI Hearing Assistant

A judge has a long hearing transcript and many pages of rules. This app reads the transcript, finds the important facts, matches them with the real U.S. rules, and shows a suggestion **with proof**. The judge then accepts, changes or rejects it.

The example uses U.S. Social Security disability hearings, because the rule there (20 CFR 404.1520) is a clear five-step test.

> This is a learning project. Use only made-up transcripts. It is not legal advice and must not be used on real cases.

## 1. Project status

- The app, 28 tests and the 40-case evaluation run locally with a stand-in AI (simple word matching).
- The Google Cloud code (Gemini, Eventarc, Cloud Run, Cloud Build) is written but not deployed yet. There is no real AI score yet.

## 2. The big picture

```
Judge's browser
     | uploads a .txt file
     v
hearing-api (Cloud Run) ---> Cloud Storage bucket
     ^                              | "new file" event
     | reads results                v
     |                          Eventarc
     |                              | calls
     |                              v
Firestore <---------------- hearing-worker (Cloud Run) <---> Gemini
(cases + regulations)
```

What each part is:

- **Cloud Storage**: a folder in the cloud. Like Azure Blob or S3.
- **Eventarc**: a doorbell. When a file arrives, it calls the worker. Like Azure Event Grid.
- **Cloud Run**: runs a Docker container and stops when there is no work. Like Azure Container Apps.
- **Firestore**: a database of JSON-style documents. It can also search by meaning.
- **Gemini**: Google's AI model, used through Vertex AI (Google is renaming this "Agent Platform").
- **Cloud Build**: runs tests and deploys. Like GitHub Actions.

**Why event-driven?** The upload finishes at once and the slow AI work happens behind. If the worker fails, the event is sent again, so no file is lost.

## 3. What happens to one transcript

1. **Clean.** Split the text into numbered lines. Hide Social Security numbers, phones and emails.
2. **Find facts.** Gemini returns facts. Each needs a line number and an exact quote.
3. **Check quotes.** Our code looks for each quote in the transcript. If it is not there, the fact is deleted. This catches made-up facts.
4. **Find rules.** For each step, search the regulation pieces closest in meaning. This is called **RAG**: first find the right text, then ask the AI.
5. **Ask one small question.** Gemini answers YES, NO or UNCLEAR for that step.
6. **Check the answer.** A YES or NO without a real fact and a real rule becomes UNCLEAR.
7. **Join the answers.** Plain Python (`app/steps.py`) does this, not the AI. So the result can always be explained.
8. **Judge reviews.** The judge's choice and reason are saved. Old reviews are never overwritten.

The five questions:

| Step | Question | Test ends here if |
|---|---|---|
| 1 | Doing significant paid work now? | YES → not disabled |
| 2 | Severe medical problem, 12 months or more? | NO → not disabled |
| 3 | Is it on the official list? | YES → disabled |
| 4 | Can still do past work? | YES → not disabled |
| 5 | Can do other work? | YES → not disabled, NO → disabled |

If a step is UNCLEAR, the result is "More evidence is needed". The real regulation has a few exceptions that this project leaves out.

**What is an embedding?** A list of numbers that stands for the meaning of a text. Texts with close meaning have close numbers. So "I stopped my job" can find the rule about "work activity" with no shared words.

## 4. What each file does

| File | Job |
|---|---|
| `app/config.py` | All settings |
| `app/transcript.py` | Cleans text, hides private details |
| `app/models.py` | The exact shape the AI must answer in |
| `app/ai.py` | Prompts and Gemini calls, plus a fake AI for free tests |
| `app/guardrails.py` | Checks the AI's facts and answers |
| `app/steps.py` | The five-step rule |
| `app/store.py` | Saves and searches data |
| `app/pipeline.py` | Runs all the steps in order |
| `app/worker.py` | Service that receives the event |
| `app/api.py`, `app/static/index.html` | Web page for the judge |
| `scripts/` | Load rules, set up, deploy, clean up |
| `evals/` | The exam: 40 cases, scorer and limits |
| `tests/` | 28 tests |

---

# Part A. Run it free, with no cloud (do this first)

Use Google Cloud Shell (https://shell.cloud.google.com). It runs in the browser, so nothing is installed on your laptop.

Click the three dots, choose **Upload**, and pick the zip. Then:

```bash
unzip genai-hearing-assistant.zip && cd genai-hearing-assistant
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
LOCAL_MODE=1 uvicorn app.api:app --port 8080
```

Click **Web Preview → Preview on port 8080**. To upload from the page, use the files in `data/transcripts` (from the zip on your laptop).

Expected results:

| File | Result |
|---|---|
| case-001-back-injury | Points to disabled, step 5 |
| case-002-still-working | Points to not disabled, step 1 |
| case-003-missing-evidence | More evidence needed, step 2 |

This mode uses simple word matching, **not real AI**. It only shows how the app works. Press Ctrl+C to stop.

# Part B. Put it on Google Cloud

**Step 1. Make a new project.** Use your personal Google account. In the console, create a project and link billing. Then go to **Billing → Budgets & alerts** and make a small budget. A budget only sends an email. It does not stop spending.

```bash
gcloud config set project YOUR_PROJECT_ID
```

**Step 2. Create the resources.** Makes the buckets, database, image store and four service accounts. Each account gets only the access it needs.

```bash
scripts/1_setup.sh
```

**Step 3. Load the real rules.** Downloads 20 CFR Part 404, cuts out 24 sections, turns them into embeddings and saves them. Then `5_eval_access.sh` lets Cloud Build run the exam before each deploy.

```bash
source scripts/env.sh
python -m scripts.load_regulations --dry-run   # look first, saves nothing
python -m scripts.load_regulations             # save for real
scripts/5_eval_access.sh                       # needed once, then wait 2 minutes
```

If both government sites refuse the download, open https://www.govinfo.gov/bulkdata/ECFR/title-20 in your browser, save the XML, upload it to Cloud Shell and add `--file ECFR-title20.xml`.

**Step 4. Deploy.** Cloud Build tests the code, gives the AI a quick exam, builds the image and deploys both services.

```bash
scripts/2_deploy.sh
```

**Step 5. Connect the doorbell.** In a new project this may fail a few times, so the script waits and tries again.

```bash
scripts/3_event_trigger.sh
```

**Step 6. Test the pipeline.** Wait 2 minutes, then:

```bash
gcloud storage cp data/transcripts/case-001-back-injury.txt gs://$BUCKET/transcripts/
gcloud run services logs read hearing-worker --region=$REGION --limit=30
```

Look for `status=DONE`.

**Step 7. Open the web page.** The service is private, so open it through a safe tunnel:

```bash
gcloud run services proxy hearing-api --region=$REGION --port=8080
```

Then use **Web Preview → port 8080**. If it asks for a missing component, install it with the command it prints.

Real AI answers can differ a little each time, and may differ from the demo table.

# Part C. Automatic deploy from GitHub

1. Put the code in your own GitHub repository, on branch `main`.
2. In the console open **Cloud Build → Repositories → 2nd gen**, choose region **us-central1**, create a connection to GitHub, and link the repository.
3. Run this with the two names you see on that page:

```bash
scripts/4_github_trigger.sh CONNECTION_NAME LINKED_REPOSITORY_NAME
```

Now each push to `main` does this: **test → exam → build → push → deploy**. If a test or the exam fails, nothing is deployed.

**Code versioning:** each image is tagged with the Git commit id. So you always know which code is running. To go back to an old version:

```bash
gcloud run revisions list --service=hearing-worker --region=$REGION
gcloud run services update-traffic hearing-worker --region=$REGION --to-revisions=OLD_REVISION=100
```

After a rollback, traffic stays on that old version. When the fix is ready, run the same command with `--to-latest`.

# Part D. Evaluation: give the AI an exam

We have 40 made-up hearings where the right answer is known. The app answers them and gets a score. If the score is too low, Cloud Build stops and the new version is **not** deployed.

**One time only:** let Cloud Build use Gemini and read the rules. The rules must already be loaded (Part B, step 3).

```bash
scripts/5_eval_access.sh
```

**Run the full exam yourself:**

```bash
source .venv/bin/activate && source scripts/env.sh
python -m evals.run_eval
```

This calls the real Gemini, so it costs a little: up to 240 writing calls for 40 cases. Reports are saved in `evals/results/`.

| Score | Simple meaning | Limit |
|---|---|---|
| Right final suggestion | Was the end result correct? | 80% or more |
| Right answer per step | Was each YES / NO / UNCLEAR correct? | 85% or more |
| Search found a right rule | Did the search bring a useful rule? | 90% or more |
| False quotes | Quotes that are not in the transcript | 10% or less |
| Opposite result | Said "disabled" for "not disabled", or the reverse. The worst mistake | 5% or less |

The limits are my starting guesses. After your first real run, change them in `evals/limits.json` to sit a little below your score.

**The 8 groups:** still working, not severe, on the list, can do past work, can do other work, no work possible, missing evidence, and tricky cases (such as a hidden command in the testimony).

**In Cloud Build** only the quick set of 12 cases runs, to save time and money. Change `_EVAL_SET` in `cloudbuild.yaml` to `all` or `off`. With 12 cases, one opposite result is already enough to stop the deploy.

**How to improve a low score**

1. Open the report and read "Wrong cases". It shows the step that went wrong and the AI's reason.
2. Low "found a right rule"? The search is the problem. Try a higher `REGS_PER_STEP` in `app/config.py`.
3. Good search but wrong answers? The prompt is the problem. Change it in `app/ai.py`.
4. Change one thing, run again, and compare the two reports.

**Be honest about the score:** the cases are short, made-up and written from templates, and no legal expert checked them. A high score here does not prove the app works on real hearings. If you keep tuning on the same 40 cases, the score will look better than it really is, so add new cases sometimes (`evals/make_cases.py`).

# Part E. Delete everything

```bash
scripts/9_cleanup.sh
```

The surest way is to delete the whole project in the console.

## Common problems

| Problem | Reason and fix |
|---|---|
| Trigger: permission denied | New permissions are slow. Wait 5 minutes, run script 3 again |
| Uploaded, but no case appears | File must be in `transcripts/` and end in `.txt`. New triggers need about 2 minutes |
| Case says Failed: no lines found | Each line must look like `JUDGE: text`, with the name in capitals |
| "No regulations are loaded" | Do Part B, step 3 |
| Search says an index is needed | The index is still building. Check **Firestore → Indexes** |
| Gemini 404, model not found | Models retire. Change `_GEN_MODEL` in `cloudbuild.yaml` and deploy again |

## Known limits

- No login for each judge yet.
- Names are not hidden, only Social Security numbers, phones and emails. The original file in the bucket is not cleaned.
- Test cases are synthetic and were not checked by a legal expert.
- A quote can be real but understood wrongly, so a human must always review.
