"""
Writes the hand-written redemption steps for open offers into data/offers.json.

Each step states only what the vendor page said when it was read on 2027-01-01. Offers that are not
open have no entry here: their steps are not published. No voucher codes are stored, and the
"cart_balance_verified" strings are expectations, not the result of a test checkout.

Run by hand after editing: python -m src.enrich_redemption
"""

import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "offers.json"

_FREE = "$0.00 expected (per hand-maintained policy note; not test-purchased)"

REDEMPTION_MAP = {
    "oracle-oci-free-cert": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oci-foundations-associate/163541",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an OCI Foundations Associate and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "oracle-oci-ai-foundations": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oci-ai-foundations-associate/163544",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an OCI AI Foundations Associate and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "oracle-agentic-ai-foundations": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oracle-agentic-ai-foundations-associate/163239",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an Oracle Agentic AI Foundations Associate and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "oracle-ai-database-foundations": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oracle-ai-database-foundations-associate/162213",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an Oracle AI Database Foundations Associate and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "oracle-multicloud-foundations": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oracle-multicloud-foundations-associate/166469",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an Oracle Multicloud Foundations Associate and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "oracle-fusion-ai-agent-studio": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/oracle-ai-agent-studio-for-fusion-applications-foundations-associate-training-and-certification/151552",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Oracle AI Agent Studio for Fusion Applications Foundations Associate: Training and Certification and choose Enroll in this path.",
            "Work through the course. Then register for the online certification exam at the end of the path, which takes 1h 0m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "fortinet-cybersecurity-fundamentals": {
        "redemption_portal": "https://www.fortinet.com/training/cybersecurity-professionals",
        "portal_name": "Fortinet Training Institute",
        "checkout_field": "No voucher: the courses are free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Fortinet training page for cybersecurity professionals.",
            "Choose a free self-paced course.",
            "Skip the on-demand labs if you do not want to pay. They are sold separately.",
        ],
    },
    "gitlab-certified-associate": {
        "redemption_portal": "https://about.gitlab.com/professional-services/education/",
        "portal_name": "GitLab University",
        "checkout_field": "No voucher: the self-paced courses are free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open GitLab University and register for an account.",
            "Choose a learning path such as GitLab Fundamentals.",
            "Do not enrol in a certification exam unless you want to pay for it.",
        ],
    },
    "ibm-skillsbuild-cybersecurity": {
        "redemption_portal": "https://skillsbuild.org/",
        "portal_name": "IBM SkillsBuild",
        "checkout_field": "No voucher: the learning is free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Sign up on IBM SkillsBuild.",
            "Open the learning catalog and filter by topic, such as Cybersecurity.",
            "Look for courses marked as earning a digital credential if you want one. Not every course gives one.",
        ],
    },
    "cisco-netacad-cyberops": {
        "redemption_portal": "https://www.netacad.com/courses/introduction-to-cybersecurity",
        "portal_name": "Cisco Networking Academy",
        "checkout_field": "No voucher: the course is marked free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Introduction to Cybersecurity page on Cisco Networking Academy.",
            "Sign up or log in, then choose the self-paced version.",
            "Work through the course. It is listed as 6 hours with 7 labs.",
        ],
    },
    "aws-cloud-quest-practitioner": {
        "redemption_portal": "https://aws.amazon.com/training/digital/immersive-learning/",
        "portal_name": "AWS Skill Builder",
        "checkout_field": "No voucher: create a free account",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free AWS Skill Builder account.",
            "Open the digital courses, or try AWS Cloud Quest with limited access.",
            "Do not start a subscription unless you want to pay for full access.",
        ],
    },
    "oracle-oci-architect-associate": {
        "redemption_portal": "https://mylearn.oracle.com/ou/learning-path/become-an-oci-architect-associate/162234",
        "portal_name": "Oracle MyLearn",
        "checkout_field": "No voucher: the exam is marked Free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create a free Oracle account, or sign in to Oracle MyLearn.",
            "Open the learning path Become an OCI Architect Associate and choose Enroll in this path.",
            "Work through the course and the practice exam. Then register for the online certification exam at the end of the path, which takes 1h 30m.",
            "Check that the exam still says Free before you register. The page gives no end date.",
        ],
    },
    "gcp-cloud-skills-boost": {
        "redemption_portal": "https://www.skills.google/paths",
        "portal_name": "Google Skills",
        "checkout_field": "No voucher: join with the no-cost subscription",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Google Skills paths page and choose Join GEAR (the Gemini Agent Ready program).",
            "Join through the no-cost subscription, which gives 35 credits a month for hands-on learning.",
            "Spend the credits on labs. Work beyond 35 credits a month is not covered by this offer.",
        ],
    },
    "snowflake-hands-on-essentials": {
        "redemption_portal": "https://learn.snowflake.com/en/pages/hands-on-essentials-track/",
        "portal_name": "Snowflake University",
        "checkout_field": "No voucher: the courses are free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Hands-On Essentials track and pick a workshop.",
            "Do the lab work and submit proof of it. It is graded automatically.",
            "If you pass, you get a badge. Many of the badges are free, not all: check before you start.",
        ],
    },
    "mongodb-developer-cert": {
        "redemption_portal": "https://learn.mongodb.com/pages/certification-program",
        "portal_name": "MongoDB University",
        "checkout_field": "Not stated on the vendor page",
        "application_flow_type": "Training Milestone Token",
        "cart_balance_verified": "$0.00 expected for students and educators; half price for everyone else (not test-purchased)",
        "instructions": [
            "Students and educators: join the MongoDB student or educator program from the certification page.",
            "Complete a Learning Path through that program to get the free exam.",
            "Everyone else: completing a Learning Path gives 50% off, so you still pay the other half.",
        ],
    },
    "juniper-open-learning": {
        "redemption_portal": "https://networking-training.hpe.com/content/user_activity_info.aspx?id=11478",
        "portal_name": "HPE Networking Open Learning",
        "checkout_field": "Exam voucher, issued after the Voucher Assessment Test",
        "application_flow_type": "Checkout Promo Code",
        "cart_balance_verified": "About $50 Co-Pay (75% discount voucher; not free)",
        "instructions": [
            "Log in to the learning portal, or create an account with 'Guest user access'.",
            "Complete all modules of an associate-level (JNCIA) course and score 70% or higher on the Voucher Assessment Test.",
            "Use the 75% discount voucher on the live exam. You still pay about $50.",
            "Take the exam within the 30-day window, before the voucher expires.",
        ],
    },
    "qualys-certified-specialist": {
        "redemption_portal": "https://www.qualys.com/training",
        "portal_name": "Qualys Certification and Training Center",
        "checkout_field": "No voucher: the training is free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Create an account on the Qualys training page, or log in.",
            "Take a self-paced or instructor-led course from the certified courses list.",
            "The page says you can get certified through this training. It does not describe the assessment.",
        ],
    },
    "databricks-genai-fundamentals": {
        "redemption_portal": "https://www.databricks.com/learn/training/certification",
        "portal_name": "Databricks Certification and Badging",
        "checkout_field": "No voucher: badges are free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Accreditations list and choose Generative AI Fundamentals.",
            "Take the free on-demand training, then the unproctored assessment to earn the badge.",
            "This is a badge. Databricks certifications are separate proctored exams that cost $200.",
        ],
    },
    "databricks-lakehouse-fundamentals": {
        "redemption_portal": "https://www.databricks.com/learn/training/certification",
        "portal_name": "Databricks Certification and Badging",
        "checkout_field": "No voucher: badges are free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Open the Accreditations list and choose Databricks Fundamentals.",
            "Take the free on-demand training, then the unproctored assessment to earn the badge.",
            "This is a badge. Databricks certifications are separate proctored exams that cost $200.",
        ],
    },
    "aws-educate-badges": {
        "redemption_portal": "https://aws.amazon.com/education/awseducate/",
        "portal_name": "AWS Educate",
        "checkout_field": "No voucher: the training is free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Register with an email address. No credit card is needed.",
            "Choose a course, such as Getting Started with Storage or Getting Started with Compute, and do the hands-on labs.",
            "AWS certification exams are separate and are not part of this offer.",
        ],
    },
    "linux-foundation-intro-linux": {
        "redemption_portal": "https://training.linuxfoundation.org/training/introduction-to-linux/",
        "portal_name": "Linux Foundation Training",
        "checkout_field": "No voucher: the course is free",
        "application_flow_type": "Direct Assessment Launch",
        "cart_balance_verified": _FREE,
        "instructions": [
            "Log in to the Linux Foundation portal before enrolling.",
            "Open the Introduction to Linux course page and choose Enroll Today.",
            "The page calls the course free. It does not say whether a certificate is.",
        ],
    },
}


def enrich_offers() -> None:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    updated = 0
    for offer in data["offers"]:
        meta = REDEMPTION_MAP.get(offer["id"])
        if not meta:
            continue
        for field in ("redemption_portal", "checkout_field", "application_flow_type", "cart_balance_verified"):
            offer[field] = meta[field]
        offer["claim_steps"] = " ".join(meta["instructions"])
        offer["redemption_guide"] = {
            "portal_name": meta["portal_name"],
            "portal_url": meta["redemption_portal"],
            "field_location": meta["checkout_field"],
            "flow_type": meta["application_flow_type"],
            "verified_cart_balance": meta["cart_balance_verified"],
            "instructions": meta["instructions"],
        }
        updated += 1
    DATA_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8", newline="\n")
    print(f"Updated the redemption steps of {updated} offers in {DATA_FILE}")


if __name__ == "__main__":
    enrich_offers()
