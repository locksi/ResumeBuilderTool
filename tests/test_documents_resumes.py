import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from apps.ats_engine.document_checks import check_rendered
from apps.candidates.models import Candidate
from apps.documents import files
from apps.documents.parsing import parse_resume
from apps.documents.services import import_document, merge_extraction
from apps.resumes import services
from apps.resumes.builder import from_profile
from apps.resumes.render import render, validate_export
from apps.resumes.templates_catalog import TEMPLATES, clean_settings, default_settings

RESUME = """TAYLOR BROWN
taylor@example.com | +1 876 555 0188 | linkedin.com/in/taylorbrown

Professional Summary
Network technician with campus networking experience.

Work Experience
Network Technician - Acme Networks
Jan 2020 - Present
- Configured Cisco routers and switches.
- Resolved 30 tickets per week.

Help Desk Assistant, Beta School
March 2018 – December 2019
• Supported staff computers.

Education
Bachelor of Science in Information Technology - Example University (2017)

Certifications
CCNA - Cisco (2021)

Skills
Networking, Cisco, DNS; DHCP | Firewalls

Languages
English, Spanish (Intermediate)
"""


def test_parse_resume_fields():
    data = parse_resume(RESUME)
    assert data["contact"]["full_name"] == "Taylor Brown"
    assert data["contact"]["email"] == "taylor@example.com"
    assert data["contact"]["linkedin_url"].endswith("/in/taylorbrown")
    first, second = data["employment"]
    assert (first["title"], first["employer"], first["start_date"], first["is_current"]) == (
        "Network Technician",
        "Acme Networks",
        "2020-01-01",
        True,
    )
    assert len(first["bullets"]) == 2
    assert (second["title"], second["employer"], second["end_date"]) == ("Help Desk Assistant", "Beta School", "2019-12-01")
    assert data["education"][0]["institution"] == "Example University"
    assert data["certifications"][0]["name"] == "CCNA"
    assert {"Networking", "DNS", "DHCP", "Firewalls"} <= {s["name"] for s in data["skills"]}


@pytest.mark.parametrize(
    "name,data",
    [
        ("a.exe", b"MZ"),
        ("a.pdf", b"not a pdf"),
        ("a.docx", b"PK\x03\x04junk"),
        ("a.txt", b"\x00\x01"),
        ("a.pdf", b""),
        ("a.png", b"GIF89a"),
    ],
)
def test_rejects_bad_uploads(name, data):
    with pytest.raises(files.InvalidDocument):
        files.validate_upload(name, data)


def test_upload_size_limit(settings):
    settings.MAX_UPLOAD_BYTES = 10
    with pytest.raises(files.InvalidDocument):
        files.validate_upload("a.txt", b"x" * 11)


def test_ocr_of_image_and_scanned_pdf():
    image = Image.new("RGB", (1400, 500), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 48)
    draw.text((40, 60), "Taylor Brown\ntaylor@example.com\nSkills\nLinux, Docker", fill="black", font=font, spacing=30)
    for extension, fmt in (("png", "PNG"), ("pdf", "PDF")):
        buffer = io.BytesIO()
        image.save(buffer, fmt, resolution=150)
        text, ocr = files.extract_text(extension, buffer.getvalue())
        assert ocr and "taylor@example.com" in text and "Docker" in text, extension


@pytest.mark.django_db
def test_import_review_merge_keeps_provenance(org, user):
    candidate = Candidate.objects.create(organization=org, full_name="Taylor Brown", email="old@example.com")
    document = import_document(candidate, "cv.txt", RESUME.encode(), user)
    assert any(c["field"] == "email" for c in document.extraction.conflicts)
    assert not candidate.employment.exists(), "nothing enters the profile before review"
    approved = dict(document.extraction.data)
    approved["contact"] = {"email": "taylor@example.com"}
    counts = merge_extraction(document.extraction, approved, user)
    assert counts["employment"] == 2 and counts["certifications"] == 1
    job = candidate.employment.first()
    assert job.status == "USER_CONFIRMED" and job.source_document == document and "Acme" in job.source_text
    with pytest.raises(files.InvalidDocument):
        merge_extraction(document.extraction, approved, user)
    with pytest.raises(files.InvalidDocument):
        import_document(candidate, "cv.txt", RESUME.encode(), user)


@pytest.mark.django_db
@pytest.mark.parametrize("template", list(TEMPLATES))
def test_every_template_exports_extractable_text(alex, template):
    content = from_profile(alex, template)
    for fmt in ("pdf", "docx", "txt", "md", "json"):
        data = render(content, fmt, template, default_settings("JM"))
        report = validate_export(content, fmt, data)
        assert report["ok"], (fmt, report)
    pdf = render(content, "pdf", template, default_settings("US"))
    assert not [i for i in check_rendered(content, pdf) if i["severity"] != "minor"]


@pytest.mark.django_db
def test_pdf_and_docx_import_round_trip(alex):
    content = from_profile(alex)
    for extension in ("pdf", "docx"):
        data = render(content, extension, "ats_standard", default_settings())
        text, ocr = files.extract_text(extension, data)
        parsed = parse_resume(text)
        assert not ocr
        assert parsed["contact"]["email"] == alex.email
        assert [e["employer"] for e in parsed["employment"]] == ["Blue Harbour Data Ltd", "Cedar Valley College"], extension


@pytest.mark.django_db
def test_versions_restore_and_unverified_facts_excluded(alex, user):
    alex.skills.create(name="Kubernetes", status="UNVERIFIED")
    resume = services.create_resume(alex, "CV", user=user)
    assert "Kubernetes" not in resume.versions.first().content["sections"][1]["keywords"]
    resume.draft["header"]["headline"] = "Changed"
    resume.save()
    second = services.save_version(resume)
    assert second.number == 2
    assert any("Changed" in line for line in services.diff_versions(resume.versions.get(number=1), second))
    restored = services.restore_version(resume.versions.get(number=1))
    assert restored.number == 3 and restored.content["header"]["headline"] != "Changed"


@pytest.mark.django_db
def test_page_limit_trims_bullets(alex):
    job = alex.employment.first()
    job.bullets = [f"Maintained Linux service number {i} with careful monitoring and documentation for the team." for i in range(90)]
    job.save()
    content, removed = __import__("apps.resumes.render", fromlist=["x"]).fit_to_pages(
        from_profile(alex), "ats_standard", {**default_settings(), "max_pages": 1}
    )
    assert removed and content.section("experience").items[0].bullets


def test_layout_settings_cannot_inject_css():
    cleaned = clean_settings({"font": "x; } body { display:none", "accent": "red;}", "font_size": "999"})
    assert cleaned["font"] == "" and cleaned["accent"] == "" and cleaned["font_size"] == 13.0


def test_a_skill_list_wrapped_over_two_lines_is_not_split():
    from apps.documents.parsing import parse_resume

    parsed = parse_resume("Alex Doe\nSkills\nScheduling, Microsoft Excel, Customer\nservice, Filing\n")
    assert [s["name"] for s in parsed["skills"]] == ["Scheduling", "Microsoft Excel", "Customer service", "Filing"]
