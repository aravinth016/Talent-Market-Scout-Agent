# Demo walkthrough (2–3 minutes)

## Before recording

- Activate `.venv` and run `python -m streamlit run app.py`.
- Confirm `.env` has working Adzuna and OpenRouter keys; keep it off camera.
- Use a specific role and city for the main run, and use Quick mode to keep the live wait short.
- Have the clear and ambiguous sample briefs available as a backup if an API is slow.

## Recording outline

**0:00–0:25 — Problem and output**  
“Talent Market Scout helps a hiring team understand the market for a role and location. It searches real postings and produces a brief covering demand, employers, skills, salary evidence, and hiring outlook, with links back to the listings.”

**0:25–0:55 — Graph and state**  
Show `graph.py`. Point out the typed `ScoutState`, request-clarity route, clarification pause, plan-approval pause, Adzuna tool call, low-volume retry route, and brief generation. Mention that a checkpointer resumes the same thread and the LangGraph Store remembers currency.

**0:55–1:25 — Human review**  
In Streamlit, enter a vague request such as Engineer / India. Explain the warning and supply a specific role and city. Show the proposed search plan and edit or approve it. This demonstrates that the API fetch begins only after approval.

**1:25–2:10 — Results**  
Show the brief first, then open the job-postings page. Point out the 25-posting pages, source links, and job details. Explain Quick versus Full search depth and the salary comparability note.

**2:10–2:40 — Evidence and limitations**  
Show the JSON sample run and explain the run notes, confidence labels, and assumptions. Be clear that Adzuna is a sample rather than a complete labor-market census and that salary period is treated as annual because the basic search response does not provide a per-posting period.

## After recording

Save a 2–3 minute screen recording and include its share link with the repository and write-up when submitting. Do not include `.env`, API keys, or the assessment document in the recording or repository.
