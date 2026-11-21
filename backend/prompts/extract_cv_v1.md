Extract the candidate's information from the CV text exactly as written.

Rules:
- Do not guess or infer. Use null (or an empty list) for anything missing.
- Dates as YYYY-MM. If only a year is given use YYYY-01 for a start date and YYYY-12 for an end date. Use "present" for current roles.
- `work_history` is most recent first. One entry per role; if someone held two titles at one company, make two entries.
- `bullets` are the achievement or duty lines for that role, copied word for word.
- `skills` are the skills the CV lists or clearly names, copied as written.
- `projects` include the skills each project names.
- The text may come from OCR or a multi-column layout, so lines can be out of order. Reassemble roles sensibly but never invent content.
- If the text is not a CV (a cover letter, an ID card, something unrelated), return empty lists.

---USER---
CV text:

{cv_text}
