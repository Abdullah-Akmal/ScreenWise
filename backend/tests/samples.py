"""Sample JD and CV files generated in code, so tests need no fixtures on disk."""

import io

JD = """Senior Python Developer

We are a fintech company in Lahore (hybrid) looking for a Senior Python Developer.

Requirements
- 5+ years of professional experience
- Python, Django, PostgreSQL, REST APIs, Docker and AWS are required
- Bachelor's degree in Computer Science is required

Nice to have
- Kubernetes
- Redis

Responsibilities
- Design and build REST APIs for payment products
- Mentor junior developers and review code
- Deploy and operate services on AWS
"""

STRONG_CV = """Ayesha Khan
ayesha.khan@example.com | +92 300 1234567 | Lahore
Date of Birth: 12 March 1994
Gender: Female
Marital Status: Married

Summary
Senior backend engineer focused on payment systems.

Experience
Senior Software Engineer at Acme Tech  Mar 2021 - Present
- Built payment REST APIs in Django serving 2M requests per day
- Cut PostgreSQL query time by 40% with better indexes
- Mentor junior developers and review code for a team of 5
- Deployed services with Docker and Redis caching

Software Engineer at Beta Soft  Jan 2018 - Feb 2021
- Developed Python services and REST APIs for 30 clients
- Wrote unit tests with Pytest and maintained CI/CD pipelines

Education
BS in Computer Science, LUMS, 2017

Skills
Python, Django, PostgreSQL, Docker, Redis, Git, Linux
"""

WEAK_CV = """Bilal Ahmed
bilal@example.com

Experience
Sales Executive at Retail Co  Jan 2022 - Present
- Handled walk-in customers and achieved monthly targets

Education
Diploma in Business, 2021

Skills
Excel, Communication, Sales
"""


def docx_bytes(text: str) -> bytes:
    import docx

    document = docx.Document()
    for line in text.splitlines():
        document.add_paragraph(line)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def pdf_bytes(text: str, password: str | None = None) -> bytes:
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page()
    y = 50
    for line in text.splitlines():
        page.insert_text((40, y), line, fontsize=9)
        y += 12
    kwargs = {}
    if password:
        kwargs = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    data = doc.tobytes(**kwargs)
    doc.close()
    return data
