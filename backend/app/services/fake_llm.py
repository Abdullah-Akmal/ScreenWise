"""Heuristic stand-ins for the three AI calls.

Used in tests and when no GEMINI_API_KEY is set, so the whole pipeline runs
offline and deterministically. These are keyword rules, not judgement: scores
produced with them are labelled "fake-heuristic-v1" and shown as demo output.
"""

import re
from datetime import date

from app.services.skill_match import skill_pattern

VOCAB = [
    "Python", "Django", "Flask", "FastAPI", "JavaScript", "TypeScript", "React", "Next.js", "Vue", "Angular",
    "Node.js", "Express", "Java", "Spring Boot", "Kotlin", "Swift", "Flutter", "React Native", "C++", "C#",
    ".NET", "PHP", "Laravel", "Ruby on Rails", "Go", "Rust", "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis",
    "Elasticsearch", "Kafka", "RabbitMQ", "Celery", "REST APIs", "GraphQL", "gRPC", "Docker", "Kubernetes",
    "AWS", "Azure", "GCP", "Terraform", "CI/CD", "Jenkins", "GitHub Actions", "Git", "Linux", "Nginx",
    "HTML", "CSS", "Tailwind", "Machine Learning", "Deep Learning", "PyTorch", "TensorFlow", "Pandas", "NumPy",
    "scikit-learn", "NLP", "Data Analysis", "Power BI", "Tableau", "Excel", "Figma", "Selenium", "Pytest",
    "Unit Testing", "Agile", "Scrum", "Jira", "Microservices", "Android", "iOS", "Firebase", "Communication",
    "Leadership", "Project Management", "Customer Service", "Sales", "Recruitment", "Accounting", "SEO",
    "Content Writing", "Digital Marketing", "QuickBooks", "SAP",
]
SYNONYMS = {
    "JavaScript": ["JS"], "TypeScript": ["TS"], "PostgreSQL": ["Postgres"], "Kubernetes": ["K8s"],
    "REST APIs": ["REST API", "RESTful", "REST"], "Node.js": ["NodeJS", "Node"], "Next.js": ["NextJS"],
    "AWS": ["Amazon Web Services", "EC2", "S3"], "GCP": ["Google Cloud"], "CI/CD": ["CI CD", "continuous integration"],
    "Machine Learning": ["ML"], "React": ["ReactJS", "React.js"], "Django": ["Django REST Framework", "DRF"],
    "C#": ["C Sharp"], ".NET": ["dotnet", "ASP.NET"], "MongoDB": ["Mongo"],
}
NICE_WORDS = re.compile(r"nice[\s-]to[\s-]have|preferred|bonus|\bplus\b|good to have|desirable|advantage", re.I)
MUST_HEAD = re.compile(r"requirement|must[\s-]have|required|qualification|what you need|skills", re.I)
RESP_HEAD = re.compile(r"responsibilit|what you.ll do|duties|the role|you will", re.I)
BULLET = re.compile(r"^\s*(?:[-•*·●▪]|\d+[.)])\s+")
SENIORITY = [
    ("intern", r"\bintern(ship)?\b|trainee"),
    ("junior", r"\bjunior\b|\bjr\b|associate|entry[\s-]level|graduate"),
    ("senior", r"\bsenior\b|\bsr\b"),
    ("lead", r"\blead\b|principal|staff|architect"),
    ("manager", r"manager|head of|director|\bvp\b|chief"),
]
RANK = {"intern": 0, "junior": 1, "mid": 2, "senior": 3, "lead": 4, "manager": 5}
DEGREE = re.compile(
    r"\b(ph\.?d|doctorate|m\.?s\.?c?|m\.?b\.?a|m\.?phil|master'?s?|b\.?s\.?c?s?|b\.?e|b\.?tech|b\.?b\.?a|b\.?com|"
    r"bachelor'?s?|diploma|intermediate|f\.?sc|matric|a[\s-]levels?)\b",
    re.I,
)
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_DATE = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+\d{4}|\d{1,2}[/.]\d{4}|\d{4}[-.]\d{2}|\d{4})"
DATE_RANGE = re.compile(rf"({_DATE})\s*(?:-|–|—|to|until)\s*({_DATE}|present|current|now|till date|to date)", re.I)
# A CNIC like 35202-1234567-8 is 5-7-8 digits: not a date range. Reject those first.
_CNIC_RANGE = re.compile(r"^\d{5}-\d{7}-\d$")
STOP = set(
    "the a an and or of to in for with on at by from as is are be has have had this that will can must should "
    "experience years year more least team role work working ability strong good using used knowledge".split()
)


def seniority_of(text: str) -> str:
    found = "mid"
    for name, pat in SENIORITY:
        if re.search(pat, text, re.I):
            found = name
    return found


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z][a-z0-9+#.]{2,}", text.lower()) if t not in STOP}


def _clean(line: str) -> str:
    return BULLET.sub("", line).strip()


# ------------------------------------------------------------------ parse_jd


def parse_jd(v: dict) -> dict:
    text: str = v["jd_text"]
    lines = [ln for ln in text.splitlines() if ln.strip()]
    title = re.sub(r"^(job\s+title|position|role)\s*[:\-]\s*", "", lines[0].strip(), flags=re.I)[:120] if lines else "Untitled role"

    must, nice, responsibilities = [], [], []
    section = "must"
    for ln in lines[1:]:
        is_header = len(ln.strip()) < 60 and not BULLET.match(ln)
        if is_header:
            if NICE_WORDS.search(ln):
                section = "nice"
            elif RESP_HEAD.search(ln):
                section = "resp"
            elif MUST_HEAD.search(ln):
                section = "must"
        if section == "resp" and BULLET.match(ln) and len(responsibilities) < 8:
            responsibilities.append(_clean(ln))
        target = nice if (section == "nice" or NICE_WORDS.search(ln)) else must
        for skill in VOCAB:
            terms = [skill, *SYNONYMS.get(skill, [])]
            if any(skill_pattern(t).search(ln) for t in terms):
                if skill not in must and skill not in nice:
                    target.append(skill)

    years = re.search(r"(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?(?:years|yrs)", text, re.I)
    degree = DEGREE.search(text)
    level = None
    if degree:
        d = degree.group(1).lower().replace(".", "")
        level = "master" if d[0] == "m" and d != "matric" else "phd" if d.startswith(("ph", "doc")) else "bachelor"
    fields = [f for f in ["Computer Science", "Software Engineering", "Information Technology", "Business", "Finance", "Marketing"] if f.lower() in text.lower()]
    mode = next((m for m in ["remote", "hybrid", "onsite"] if re.search(m.replace("onsite", r"on[\s-]?site"), text, re.I)), None)
    city = next((c for c in ["Lahore", "Karachi", "Islamabad", "Rawalpindi", "Faisalabad", "Dubai", "London"] if c.lower() in text.lower()), None)

    return {
        "title": title,
        "seniority": seniority_of(title),
        "must_have_skills": [{"name": s, "synonyms": SYNONYMS.get(s, [])} for s in must],
        "nice_to_have_skills": [{"name": s, "synonyms": SYNONYMS.get(s, [])} for s in nice],
        "min_years": float(years.group(1)) if years else 0,
        "preferred_years": None,
        "education": {"level": level, "fields": fields, "required": bool(degree)},
        "certifications": [],
        "responsibilities": responsibilities,
        "location": {"city": city, "mode": mode},
        "languages": [lang for lang in ["English", "Urdu"] if lang.lower() in text.lower()],
    }


# ---------------------------------------------------------------- extract_cv


def _to_ym(raw: str, is_end: bool) -> str:
    r = raw.strip().lower().rstrip(",.")
    if r in ("present", "current", "now", "till date", "to date"):
        return "present"
    m = re.match(r"([a-z]{3})[a-z]*\.?,?\s+(\d{4})", r)
    if m and m.group(1) in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1)]:02d}"
    m = re.match(r"(\d{1,2})[/.](\d{4})", r)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = re.match(r"(\d{4})\.(\d{2})", r)  # dotted 2020.03
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.match(r"(\d{4})-(\d{2})", r)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return f"{r[:4]}-{'12' if is_end else '01'}"


def extract_cv(v: dict) -> dict:
    text: str = v["cv_text"]
    lines = [ln.rstrip() for ln in text.splitlines()]
    nonempty = [ln.strip() for ln in lines if ln.strip()]

    name = None
    if nonempty and len(nonempty[0].split()) <= 5 and not re.search(r"[\d@:]", nonempty[0]):
        name = nonempty[0]
    email = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
    phone = re.search(r"\+?\d[\d\s().-]{8,16}\d", text)

    roles, education = [], []
    section = "top"
    current = None
    prev = ""
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        low = s.lower()
        if len(s) < 40 and not BULLET.match(ln):
            if re.search(r"experience|employment|work history|career", low):
                section, current, prev = "exp", None, ""
                continue
            if re.search(r"education|academic|qualification", low):
                section, current, prev = "edu", None, ""
                continue
            if re.search(r"^(technical\s+)?skills|projects|certific|languages|summary|profile|objective|interests|references", low):
                section, current, prev = "other", None, ""
                continue
        if section == "edu":
            if DEGREE.search(s):
                year = re.findall(r"(?:19|20)\d{2}", s)
                parts = re.split(r"\s+(?:in|of)\s+|,|\||\s-\s|\s–\s", s, maxsplit=2)
                education.append(
                    {
                        "degree": DEGREE.search(s).group(0),
                        "field": parts[1].strip()[:80] if len(parts) > 1 else None,
                        "institution": parts[2].strip()[:120] if len(parts) > 2 else None,
                        "year": int(year[-1]) if year else None,
                    }
                )
            continue
        if section in ("exp", "top"):
            dr = DATE_RANGE.search(s)
            single = None
            if not dr:
                # Role line with a single date, no range: end = start.
                m = re.search(r"\b((?:19|20)\d{2}[-/.]\d{2})\b", s)
                if m and len(s) < 120:
                    single = m
            if dr and not _CNIC_RANGE.search(dr.group(1)) and not _CNIC_RANGE.search(dr.group(2)):
                head = (s[: dr.start()] + s[dr.end() :]).strip(" |,-–—()")
                if len(head) < 3:
                    head = prev
                parts = [p.strip() for p in re.split(r"\s+at\s+|\s[-–—|@]\s|,\s", head, maxsplit=1) if p.strip()]
                start_ym, end_ym = _to_ym(dr.group(1), False), _to_ym(dr.group(2), True)
                # Reject nonsense ranges: end strictly before start, or start in the future.
                # (experience.role_interval drops these too; this keeps the profile clean.)
                if end_ym != "present" and end_ym < start_ym:
                    prev = s
                    continue
                if start_ym[:4].isdigit() and int(start_ym[:4]) > date.today().year:
                    prev = s
                    continue
                current = {
                    "title": parts[0][:120] if parts else None,
                    "company": parts[1][:120] if len(parts) > 1 else None,
                    "start": start_ym,
                    "end": end_ym,
                    "bullets": [],
                }
            elif single:
                m = single
                head = (s[: m.start()] + s[m.end() :]).strip(" |,-–—()")
                # OCR junk like "[scan fragment] Webify 2022-02" must not become a role.
                if head.startswith("[") or "fragment" in head.lower() or not head:
                    prev = s
                    continue
                parts = [p.strip() for p in re.split(r"\s+at\s+|\s[-–—|@]\s|,\s", head, maxsplit=1) if p.strip()]
                if not parts:
                    prev = s
                    continue
                ym = _to_ym(m.group(1), False)
                current = {
                    "title": parts[0][:120] if parts else None,
                    "company": parts[1][:120] if len(parts) > 1 else None,
                    "start": ym,
                    "end": ym,
                    "bullets": [],
                }
            else:
                current = None
            if current is not None:
                # Same title, company and span as the last role is a duplicate (long
                # CVs and OCR repeats), not a second job.
                dup = bool(roles) and (
                    roles[-1]["title"] == current["title"]
                    and roles[-1]["company"] == current["company"]
                    and roles[-1]["start"] == current["start"]
                    and roles[-1]["end"] == current["end"]
                )
                if not dup:
                    roles.append(current)
                    section = "exp"
                prev = s
            elif current is None and (BULLET.match(ln) or len(s) > 30) and roles:
                roles[-1]["bullets"].append(_clean(ln))
                prev = s
            else:
                prev = s

    skills = [sk for sk in VOCAB if any(skill_pattern(t).search(text) for t in [sk, *SYNONYMS.get(sk, [])])]
    return {
        "name": name,
        "email": email.group(0) if email else None,
        "phone": phone.group(0).strip() if phone else None,
        "work_history": roles,
        "skills": skills,
        "education": education,
        "certifications": [],
        "projects": [],
        "languages": [lang for lang in ["English", "Urdu", "Arabic", "Punjabi"] if re.search(rf"\b{lang}\b", text, re.I)],
    }


# ------------------------------------------------------------------ evaluate


def _best_line(target: str, cv_lines: list[str]) -> tuple[float, str | None]:
    want = _tokens(target)
    if not want:
        return 0.0, None
    best, best_line = 0.0, None
    for ln in cv_lines:
        ratio = len(want & _tokens(ln)) / len(want)
        if ratio > best:
            best, best_line = ratio, ln
    return best, best_line


def evaluate(v: dict) -> dict:
    profile, criteria, cand, text = v["_profile"], v["_criteria"], v["_candidate"], v["_cv_text"]
    cv_lines = [_clean(ln)[:200] for ln in text.splitlines() if _clean(ln)]
    roles = cand.get("work_history", [])

    skills_out, shown_must, missing_must = [], [], []
    must_names = {s["name"] for s in profile.get("must_have_skills", [])}
    for s in profile.get("must_have_skills", []) + profile.get("nice_to_have_skills", []):
        pats = [skill_pattern(t) for t in [s["name"], *s.get("synonyms", [])] if t.strip()]
        hits = [ln for ln in cv_lines if any(p.search(ln) for p in pats)]
        work = [ln for ln in hits if len(ln) > 45 and ln.count(",") < 4 and not re.match(r"(technical\s+)?skills", ln, re.I)]
        if work:
            status, ev = "used_in_work", work[0]
        elif hits:
            status, ev = "listed_only", hits[0]
        else:
            status, ev = "not_shown", None
        skills_out.append({"skill": s["name"], "status": status, "evidence": ev})
        if s["name"] in must_names:
            (missing_must if status == "not_shown" else shown_must).append(s["name"])

    criteria_out = []
    for c in criteria:
        ratio, line = _best_line(c["text"], cv_lines)
        if c["type"] == "knockout":
            degree_ko = DEGREE.search(c["text"])
            if degree_ko and re.search(r"bachelor|b\.?s|degree", c["text"], re.I):
                edu_lines = [ln for ln in cv_lines if DEGREE.search(ln)]
                higher = [ln for ln in edu_lines if re.search(r"\b(ph\.?d|m\.?s\.?c?|mba|master|b\.?s\.?c?s?|b\.?e|b\.?tech|bba|b\.?com|bachelor)", ln, re.I)]
                if higher:
                    result, ev = "pass", higher[0]
                elif edu_lines:
                    result, ev = "fail", edu_lines[0]
                else:
                    result, ev = "unknown", None
            elif ratio >= 0.5:
                result, ev = "pass", line
            else:
                result, ev = "unknown", None
        else:
            result = "meets" if ratio >= 0.6 else "partial" if ratio >= 0.3 else "not_shown"
            ev = line if result != "not_shown" else None
        criteria_out.append({"criterion_id": c["id"], "result": result, "evidence": ev})

    resp_out = []
    for i, r in enumerate(profile.get("responsibilities", [])):
        ratio, line = _best_line(r, cv_lines)
        rating = min(4, round(ratio * 5))
        resp_out.append({"index": i, "rating": rating, "evidence": line if rating else None})

    title_tokens = _tokens(profile.get("title", ""))
    relevant = []
    for i, role in enumerate(roles):
        blob = " ".join([role.get("title") or "", *role.get("bullets", [])])
        skill_hit = any(skill_pattern(n).search(blob) for n in must_names)
        if skill_hit or (title_tokens & _tokens(role.get("title") or "")):
            relevant.append(i)

    edu = profile.get("education", {})
    edu_lines = [ln for ln in cv_lines if DEGREE.search(ln)]
    field_hit = next((ln for ln in edu_lines for f in edu.get("fields", []) if f.lower() in ln.lower()), None)
    if field_hit or (edu_lines and not edu.get("fields")):
        education_match, education_evidence = "meets", field_hit or edu_lines[0]
    elif edu_lines:
        education_match, education_evidence = "related", edu_lines[0]
    else:
        education_match, education_evidence = "not_shown", None

    want_rank = RANK.get(profile.get("seniority") or "mid", 2)
    have_rank = RANK[seniority_of(roles[0].get("title") or "")] if roles else 1
    diff = abs(want_rank - have_rank)
    seniority_match = "match" if diff == 0 else "one_level_off" if diff == 1 else "further"

    bullets = [b for r in roles for b in r.get("bullets", [])]
    quantified = sum(1 for b in bullets if re.search(r"\d+\s*(%|percent|x\b|k\b|m\b|users|requests|clients|customers|hours|days)|\$\s*\d", b, re.I))
    quality = {
        "quantified": min(4, quantified),
        "progression": 3 if len(roles) >= 2 and RANK[seniority_of(roles[0].get("title") or "")] >= RANK[seniority_of(roles[-1].get("title") or "")] else 2 if roles else 1,
        "clarity": 3 if roles and edu_lines else 2,
        "relevance": min(4, 1 + round(3 * len(shown_must) / max(1, len(must_names)))),
        "completeness": min(4, 1 + bool(roles) + bool(edu_lines) + bool(cand.get("skills"))),
    }

    summary = (
        (f"Shows {', '.join(shown_must[:3])}" if shown_must else "No must-have skills shown")
        + (f"; no {', '.join(missing_must[:3])} shown" if missing_must else "; all must-have skills shown")
        + "."
    )
    return {
        "skills": skills_out,
        "criteria": criteria_out,
        "responsibilities": resp_out,
        "responsibility_reason": "Keyword overlap between the CV and each responsibility (demo heuristic).",
        "relevant_role_indexes": relevant,
        "education_match": education_match,
        "education_evidence": education_evidence,
        "seniority_match": seniority_match,
        "quality": quality,
        "summary": summary,
        "red_flags": [],
        "interview_focus": [f"Probe hands-on {m} experience" for m in missing_must[:4]],
    }
