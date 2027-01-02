"""Skill and certification taxonomy.

Only true synonyms and acronyms share an entry. Related technologies (e.g. Docker vs Kubernetes,
MySQL vs PostgreSQL) are deliberately separate.
"""

import re
from functools import cache

# canonical: aliases
SKILLS: dict[str, list[str]] = {
    "Linux": [],
    "Windows Server": [],
    "Red Hat Enterprise Linux": ["RHEL"],
    "Ubuntu": [],
    "Unix": [],
    "Active Directory": ["AD DS", "AD"],
    "Group Policy": ["GPO"],
    "DNS": [],
    "DHCP": [],
    "VPN": [],
    "TCP/IP": [],
    "Networking": ["computer networking", "network administration"],
    "Firewalls": ["firewall"],
    "Cisco": [],
    "Routing": [],
    "Switching": [],
    "VLAN": ["VLANs"],
    "Virtualization": ["virtualisation"],
    "VMware": ["vSphere", "ESXi"],
    "Hyper-V": [],
    "Proxmox": [],
    "Docker": [],
    "Kubernetes": ["K8s"],
    "AWS": ["Amazon Web Services"],
    "Azure": ["Microsoft Azure"],
    "Google Cloud": ["GCP"],
    "Terraform": [],
    "Ansible": [],
    "Infrastructure as Code": ["IaC"],
    "CI/CD": ["Continuous Integration/Continuous Delivery", "continuous integration", "continuous delivery"],
    "Jenkins": [],
    "GitHub Actions": [],
    "GitLab CI": [],
    "Git": [],
    "Monitoring": [],
    "Prometheus": [],
    "Grafana": [],
    "Nagios": [],
    "Zabbix": [],
    "Backup and Recovery": ["disaster recovery", "backup & recovery"],
    "Incident Management": ["incident response"],
    "ITIL": [],
    "Help Desk": ["helpdesk", "service desk"],
    "Technical Support": ["IT support"],
    "Microsoft 365": ["Office 365", "M365", "O365"],
    "Exchange": ["Exchange Server"],
    "Cybersecurity": ["information security", "cyber security"],
    "SIEM": [],
    "Python": [],
    "Bash": ["shell scripting"],
    "PowerShell": [],
    "Java": [],
    "JavaScript": ["JS"],
    "TypeScript": [],
    "C#": [],
    "C++": [],
    "Golang": [],
    "Rust": [],
    "PHP": [],
    "Ruby": [],
    "SQL": [],
    "PostgreSQL": ["Postgres"],
    "MySQL": [],
    "SQL Server": ["MSSQL", "Microsoft SQL Server"],
    "MongoDB": [],
    "Redis": [],
    "Django": [],
    "React": ["React.js", "ReactJS"],
    "Node.js": ["NodeJS"],
    "REST APIs": ["REST API", "RESTful APIs", "RESTful services"],
    "HTML": [],
    "CSS": [],
    "Machine Learning": [],
    "Data Analysis": ["data analytics"],
    "Power BI": [],
    "Tableau": [],
    "Microsoft Excel": ["Excel"],
    "Microsoft Word": ["MS Word"],
    "Microsoft Office": ["MS Office"],
    "PowerPoint": [],
    "Google Workspace": ["G Suite"],
    "Data Entry": [],
    "Typing": [],
    "Filing": ["records management", "record keeping"],
    "Scheduling": ["calendar management"],
    "Customer Service": ["customer support"],
    "Communication": [],
    "Bookkeeping": [],
    "QuickBooks": [],
    "Accounts Payable": [],
    "Accounts Receivable": [],
    "Payroll": [],
    "Inventory Management": ["inventory control", "stock control"],
    "Logistics": [],
    "Supply Chain": ["supply chain management"],
    "Procurement": ["purchasing"],
    "Warehouse Management": ["warehousing"],
    "Fleet Management": [],
    "Forklift": [],
    "Operations Management": [],
    "Project Management": [],
    "Agile": [],
    "Scrum": [],
    "Leadership": [],
    "Team Supervision": ["supervision", "staff supervision", "supervisory"],
    "Training": ["training coordination", "instruction"],
    "Security Operations": ["security supervision", "physical security"],
    "Risk Assessment": ["risk management"],
    "Health and Safety": ["occupational safety", "OHS"],
    "Budgeting": ["budget management"],
    "Reporting": [],
    "Sales": [],
    "Marketing": [],
    "Recruiting": ["recruitment", "talent acquisition"],
    "Teaching": [],
    "Nursing": [],
    "Patient Care": [],
    "Cash Handling": [],
    "Quality Assurance": ["QA"],
    "SAP": [],
    "ERP": [],
}
CERTIFICATIONS: dict[str, list[str]] = {
    "Red Hat Certified System Administrator": ["RHCSA"],
    "Red Hat Certified Engineer": ["RHCE"],
    "CompTIA A+": [],
    "CompTIA Network+": ["Network+"],
    "CompTIA Security+": ["Security+"],
    "CompTIA Linux+": ["Linux+"],
    "Cisco Certified Network Associate": ["CCNA"],
    "Cisco Certified Network Professional": ["CCNP"],
    "AWS Certified Solutions Architect": [],
    "Microsoft Certified: Azure Administrator": ["AZ-104", "Azure Administrator Associate"],
    "Certified Kubernetes Administrator": ["CKA"],
    "Certified Information Systems Security Professional": ["CISSP"],
    "ITIL Foundation": [],
    "Project Management Professional": ["PMP"],
    "Certified Supply Chain Professional": ["CSCP"],
    "First Aid and CPR": ["CPR", "First Aid"],
    "Driver's Licence": ["driver's license", "drivers license", "driving licence"],
    "Registered Nurse": [],
    "Chartered Accountant": ["ACCA", "CPA"],
}
ALL_TERMS = {**SKILLS, **CERTIFICATIONS}
# Short aliases that collide with ordinary words must match case-sensitively.
CASE_SENSITIVE = {"AD", "JS", "QA", "Excel", "Sales", "Rust", "Typing", "Training", "Reporting", "Exchange", "Switching", "Routing"}


@cache
def _pattern(term: str) -> re.Pattern:
    flags = 0 if term in CASE_SENSITIVE else re.I
    body = re.escape(term).replace(r"\ ", r"[\s-]+")
    if term in ("Excel", "Sales", "Typing", "Training", "Reporting", "Exchange", "Switching", "Routing"):
        body = f"(?:{body}|{body.lower()})" if term != "Excel" else body
    return re.compile(rf"(?<![A-Za-z0-9+#.]){body}(?![A-Za-z0-9+#]|\.[A-Za-z0-9])", flags)


def variants(canonical: str) -> list[str]:
    return [canonical, *ALL_TERMS.get(canonical, [])]


def find_spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, canonical) for every listed term. Longer names win over names nested inside them."""
    hits = []
    for canonical in ALL_TERMS:
        for variant in variants(canonical):
            for match in _pattern(variant).finditer(text):
                hits.append((match.start(), match.end(), canonical))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept: list[tuple[int, int, str]] = []
    for start, end, canonical in hits:
        if not any(s <= start and end <= e and (e - s) > (end - start) for s, e, _ in kept):
            kept.append((start, end, canonical))
    return kept


def find_terms(text: str) -> dict[str, str]:
    """Return {canonical: surface form found}."""
    found: dict[str, str] = {}
    for start, end, canonical in find_spans(text):
        found.setdefault(canonical, text[start:end])
    return found


def canonical_of(name: str) -> str:
    cleaned = name.strip()
    for canonical in ALL_TERMS:
        if any(cleaned.lower() == v.lower() for v in variants(canonical)):
            return canonical
    return cleaned


def count_term(text: str, canonical: str) -> int:
    return sum(len(_pattern(v).findall(text)) for v in variants(canonical))
