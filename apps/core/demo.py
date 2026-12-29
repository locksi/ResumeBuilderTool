"""Synthetic demonstration data. All people, employers and contact details are fictional."""

import datetime as dt

from apps.applications.models import ApplicationPolicy, ScreeningAnswer
from apps.applications.screening import normalise
from apps.candidates.models import Candidate, CandidatePreference, Certification, Education, Employment, Skill
from apps.jobs.ingest import upsert
from apps.jobs.sources import RawJob

D = dt.date
CANDIDATES = [
    {
        "profile": dict(
            full_name="Alex Morgan (Demo)",
            email="alex.demo@example.com",
            phone="+1 876 555 0101",
            country="JM",
            city="Kingston",
            headline="Systems Administrator",
            summary="Systems administrator with experience running Linux servers, networks and virtualised infrastructure.",
        ),
        "jobs": [
            dict(
                title="Systems Administrator",
                employer="Blue Harbour Data Ltd",
                start_date=D(2021, 3, 1),
                is_current=True,
                bullets=[
                    "Administered 40 Linux servers running Red Hat Enterprise Linux and Ubuntu.",
                    "Automated server provisioning with Ansible and Python scripts.",
                    "Maintained VMware virtualization hosts and nightly backup and recovery jobs.",
                    "Deployed containerised services with Docker and monitored them with Grafana.",
                ],
            ),
            dict(
                title="IT Support Technician",
                employer="Cedar Valley College",
                start_date=D(2018, 6, 1),
                end_date=D(2021, 2, 1),
                bullets=[
                    "Provided technical support to staff through the help desk.",
                    "Managed Active Directory accounts and DNS and DHCP services.",
                    "Configured Cisco switching and VLANs across the campus network.",
                ],
            ),
        ],
        "education": dict(degree="Bachelor of Science in Computing", institution="Example University", end_date=D(2018, 5, 1)),
        "certifications": ["Red Hat Certified System Administrator"],
        "skills": [
            "Linux",
            "Red Hat Enterprise Linux",
            "Networking",
            "VMware",
            "Docker",
            "Python",
            "Ansible",
            "Bash",
            "Active Directory",
            "DNS",
            "DHCP",
            "Grafana",
            "Virtualization",
        ],
        "preference": dict(
            desired_titles=["Infrastructure Engineer", "Systems Administrator"],
            work_modes=["remote"],
            authorized_countries=["JM"],
            requires_sponsorship=True,
            willing_to_relocate=True,
            country_priority=["CA", "JM"],
            availability="4 weeks",
            preferred_salary=65000,
        ),
    },
    {
        "profile": dict(
            full_name="Jordan Reid (Demo)",
            email="jordan.demo@example.com",
            phone="+1 876 555 0102",
            country="JM",
            city="Spanish Town",
            headline="Operations and Logistics Supervisor",
            summary="Former military logistics supervisor experienced in inventory, security supervision and training.",
        ),
        "jobs": [
            dict(
                title="Logistics Sergeant",
                employer="National Defence Force (fictional)",
                start_date=D(2012, 1, 1),
                end_date=D(2023, 12, 1),
                kind="military",
                bullets=[
                    "Supervised a team of 12 responsible for inventory management and supply chain operations.",
                    "Coordinated training for new personnel.",
                    "Planned logistics and fleet movements for field exercises.",
                    "Led security supervision for storage facilities.",
                ],
            )
        ],
        "education": dict(degree="Diploma in Supply Chain Management", institution="Example Institute", end_date=D(2016, 7, 1)),
        "certifications": ["First Aid and CPR", "Driver's Licence"],
        "skills": [
            "Logistics",
            "Inventory Management",
            "Team Supervision",
            "Training",
            "Security Operations",
            "Operations Management",
            "Fleet Management",
        ],
        "preference": dict(
            desired_titles=["Operations Manager", "Logistics Supervisor"],
            authorized_countries=["JM"],
            requires_sponsorship=True,
            willing_to_relocate=False,
        ),
    },
    {
        "profile": dict(
            full_name="Sam Clarke (Demo)",
            email="sam.demo@example.com",
            phone="+1 876 555 0103",
            country="JM",
            city="Montego Bay",
            headline="Entry-level Administrative Assistant",
            summary="Recent business studies graduate with strong data entry and customer service skills.",
        ),
        "jobs": [
            dict(
                title="Office Assistant (Intern)",
                employer="Seaview Services",
                start_date=D(2025, 6, 1),
                end_date=D(2025, 9, 1),
                bullets=[
                    "Entered customer records into spreadsheets.",
                    "Answered customer service calls and scheduled appointments.",
                    "Filed documents and prepared weekly reporting.",
                ],
            )
        ],
        "education": dict(degree="Associate Degree in Business Studies", institution="Example Community College", end_date=D(2026, 5, 1)),
        "certifications": [],
        "skills": ["Data Entry", "Customer Service", "Microsoft Office", "Microsoft Excel", "Typing", "Filing", "Scheduling"],
        "preference": dict(
            desired_titles=["Administrative Assistant", "Data Entry Clerk"],
            authorized_countries=["JM"],
            willing_to_relocate=False,
            requires_sponsorship=False,
        ),
    },
]
JOBS = [
    (
        "Infrastructure Engineer",
        "Northwind Cloud (fictional)",
        "Remote - Worldwide",
        "Work from anywhere in the world.\nResponsibilities\n- Administer Linux servers and automate provisioning with Ansible.\n- Deploy and monitor Docker services.\nRequirements\n- Linux\n- Ansible\n- Docker\n- Python\nPreferred\n- Grafana\n- Kubernetes",
    ),
    (
        "Warehouse Operations Supervisor",
        "Island Freight (fictional)",
        "Kingston, Jamaica",
        "Responsibilities\n- Supervise warehouse staff and inventory control.\n- Coordinate training and fleet movements.\nRequirements\n- Inventory Management\n- Logistics\n- At least 5 years experience in logistics\nDesirable\n- Forklift",
    ),
    (
        "Administrative Assistant",
        "Palm Grove Clinic (fictional)",
        "Montego Bay, Jamaica",
        "Responsibilities\n- Data entry and filing.\n- Scheduling and customer service.\nRequirements\n- Data Entry\n- Customer Service\n- Microsoft Office",
    ),
    (
        "Senior Network Engineer",
        "Maple Grid (fictional)",
        "Toronto, Canada",
        "Requirements\n- CCNP\n- Routing\n- At least 8 years experience in networking\nWe are unable to sponsor visas.",
    ),
]


def seed(organization) -> list[Candidate]:
    created = []
    for spec in CANDIDATES:
        candidate, new = Candidate.objects.get_or_create(
            organization=organization,
            full_name=spec["profile"]["full_name"],  # type: ignore[index]
            defaults={**spec["profile"], "is_demo": True},  # type: ignore[dict-item, index]
        )
        created.append(candidate)
        if not new:
            continue
        for job in spec["jobs"]:
            Employment.objects.create(candidate=candidate, **job)  # type: ignore[arg-type]
        Education.objects.create(candidate=candidate, **spec["education"])  # type: ignore[arg-type]
        for name in spec["certifications"]:
            Certification.objects.create(candidate=candidate, name=name)
        for name in spec["skills"]:
            Skill.objects.create(candidate=candidate, name=name)
        CandidatePreference.objects.create(candidate=candidate, **spec["preference"])  # type: ignore[arg-type]
        ApplicationPolicy.objects.create(candidate=candidate)  # safe defaults: hybrid, disabled, dry run
        ScreeningAnswer.objects.create(
            candidate=candidate,
            question="What is your notice period?",
            normalized=normalise("What is your notice period?"),
            answer="4 weeks",
        )
    for title, company, location, description in JOBS:
        upsert(
            organization,
            RawJob(external_id="", title=title, company=company, location=location, description=description, url=""),
            origin="demo",
        )
    return created
