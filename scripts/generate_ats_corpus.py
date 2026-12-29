"""Build the synthetic ATS evaluation corpus. Deterministic; every person and employer is fictional.

Labels come from the generator's own choices, not from independent human annotation.
"""

import json
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "ats_corpus"

FAMILIES = {
    "infrastructure": [
        "Linux",
        "Docker",
        "Ansible",
        "VMware",
        "Python",
        "Bash",
        "Active Directory",
        "DNS",
        "Kubernetes",
        "Terraform",
        "Grafana",
        "Networking",
    ],
    "software": ["Python", "JavaScript", "PostgreSQL", "Git", "Django", "React", "REST APIs", "Docker", "AWS", "Java", "SQL"],
    "operations": [
        "Logistics",
        "Inventory Management",
        "Fleet Management",
        "Team Supervision",
        "Operations Management",
        "Training",
        "Security Operations",
        "Project Management",
    ],
    "office": ["Data Entry", "Customer Service", "Microsoft Office", "Microsoft Excel", "Scheduling", "Filing", "Typing", "Bookkeeping"],
}
# How a term may be written in the wild; index 0 is canonical.
SPELLINGS = {
    "PostgreSQL": ["PostgreSQL", "Postgres"],
    "Kubernetes": ["Kubernetes", "K8s"],
    "JavaScript": ["JavaScript", "JS"],
    "Microsoft Excel": ["Microsoft Excel", "Excel"],
    "Active Directory": ["Active Directory", "AD"],
}
TITLES = {
    "infrastructure": ["Systems Administrator", "Network Technician", "Infrastructure Engineer"],
    "software": ["Software Developer", "Web Developer", "Backend Engineer"],
    "operations": ["Operations Supervisor", "Logistics Coordinator", "Warehouse Manager"],
    "office": ["Administrative Assistant", "Data Entry Clerk", "Office Coordinator"],
}
NAMES = [
    "Avery Bell",
    "Blake Carter",
    "Casey Drew",
    "Devon Ellis",
    "Emery Ford",
    "Finley Grant",
    "Harper Hayes",
    "Indigo James",
    "Jules Kent",
    "Kai Lewis",
    "Logan Moss",
    "Marley Nash",
    "Noel Oakes",
    "Parker Quinn",
    "Quincy Reed",
    "Reese Shaw",
    "Rowan Tate",
    "Sage Underwood",
    "Shiloh Vance",
    "Skyler Wade",
    "Tatum York",
    "Teagan Zane",
    "Alexis Ward",
    "Cameron Holt",
    "Dakota Lane",
    "Elliot Park",
    "Frankie Rose",
    "Hayden Cole",
    "Jamie Frost",
    "Morgan Pike",
    "Peyton Cross",
    "Remy Stone",
]
EMPLOYERS = [
    "Harbour Point Ltd",
    "Blue Ridge Services",
    "Coral Bay Group",
    "Summit Data Inc",
    "Palm Grove Trading",
    "Northfield Systems",
    "Island Freight Co",
    "Cedar Works",
]
MANDATORY = ["Requirements", "Required skills", "Must have"]
PREFERRED = ["Preferred", "Nice to have", "Desirable"]


def spell(term, rng):
    return rng.choice(SPELLINGS.get(term, [term]))


def resumes(rng):
    for index, name in enumerate(NAMES):
        family = list(FAMILIES)[index % 4]
        skills = rng.sample(FAMILIES[family], rng.randint(4, 7))
        jobs, year = [], 2025
        for n in range(rng.randint(1, 3)):
            start = year - rng.randint(1, 4)
            jobs.append(
                {
                    "title": rng.choice(TITLES[family]),
                    "employer": rng.choice(EMPLOYERS),
                    "start_date": f"{start}-{rng.randint(1, 12):02d}-01",
                    "end_date": None if n == 0 else f"{year}-01-01",
                    "is_current": n == 0,
                    "bullets": [f"Used {spell(s, rng)} in daily work." for s in rng.sample(skills, 2)],
                }
            )
            year = start - 1
        yield {
            "id": f"r{index:02d}",
            "family": family,
            "name": name,
            "email": f"{name.split()[0].lower()}.{index}@example.com",
            "skills": skills,
            "written_skills": [spell(s, rng) for s in skills],
            "employment": jobs,
        }


def jobs(rng):
    for index in range(36):
        family = list(FAMILIES)[index % 4]
        terms = rng.sample(FAMILIES[family], 7)
        required, preferred, excluded = terms[:4], terms[4:6], terms[6]
        lines = [f"Company {index} is hiring."]
        style = index % 3
        lines.append(MANDATORY[style])
        lines += [f"- {spell(t, rng)}" for t in required]
        lines.append(PREFERRED[(index // 3) % 3])
        lines += [f"- {spell(t, rng)}" for t in preferred]
        lines.append("Responsibilities")
        lines.append(f"- Deliver day to day {family} work.")
        if index % 4 == 0:
            lines.append(f"{spell(excluded, rng)} is not required for this role.")
        if index % 6 == 1:  # requirement stated in running prose rather than a list
            required = required + [excluded]
            lines.append(f"You must also be confident with {spell(excluded, rng)}.")
        yield {
            "id": f"j{index:02d}",
            "family": family,
            "title": rng.choice(TITLES[family]),
            "description": "\n".join(lines),
            "required": required,
            "preferred": preferred,
        }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("resumes", resumes(random.Random(11))), ("jobs", jobs(random.Random(23)))):
        (OUT / f"{name}.json").write_text(json.dumps(list(rows), indent=1) + "\n")


if __name__ == "__main__":
    main()
