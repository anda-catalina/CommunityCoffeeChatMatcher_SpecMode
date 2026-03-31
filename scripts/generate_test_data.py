"""Generate a JSON file with realistic test attendees for Anda's Coffee Chat Matcher.

Produces a JSON array of attendee objects, each with a name, unique email,
and 2-8 randomly selected interest domains. Designed for load-testing the
bulk import feature on the admin page.

Usage:
    python scripts/generate_test_data.py [--domains "AI,Security,Cloud"] [output_path]

If no output path is provided, writes to ``test_attendees.json`` in the
current working directory.
"""

import argparse
import json
import random
from typing import Any

VALID_DOMAINS: list[str] = [
    "Serverless",
    "Conteneurs",
    "AI/ML",
    "Sécurité",
    "DevOps & CI/CD",
    "Données & analytique",
    "Community Building",
    "Développement de carrière",
]

FIRST_NAMES: list[str] = [
    "Marie",
    "Jean",
    "Sophie",
    "Pierre",
    "Camille",
    "Lucas",
    "Emma",
    "Louis",
    "Chloe",
    "Hugo",
    "Alice",
    "Thomas",
    "Lea",
    "Antoine",
    "Julie",
    "Nicolas",
    "Clara",
    "Maxime",
    "Sarah",
    "Alexandre",
]

LAST_NAMES: list[str] = [
    "Dupont",
    "Martin",
    "Bernard",
    "Dubois",
    "Moreau",
    "Laurent",
    "Simon",
    "Michel",
    "Lefevre",
    "Garcia",
    "Roux",
    "Fournier",
    "Girard",
    "Bonnet",
    "Lambert",
    "Fontaine",
    "Rousseau",
    "Vincent",
    "Chevalier",
    "Blanc",
]


def generate_attendees(
    count: int = 200,
    domains: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Generate test attendee records with unique emails.

    Args:
        count: Number of attendees to generate. Defaults to 200.
        domains: Optional custom domain list. When provided, attendees
            are assigned domains from this list instead of VALID_DOMAINS.

    Returns:
        list[dict]: Each dict has ``name`` (str), ``email`` (str),
            and ``domains`` (list[str]) with 2-min(8, len(domain_list))
            items drawn from the provided or default domain list.
    """
    domain_list = domains if domains is not None else VALID_DOMAINS
    max_domains = min(8, len(domain_list))
    attendees: list[dict[str, Any]] = []
    for i in range(count):
        first = random.choice(FIRST_NAMES)
        last = random.choice(LAST_NAMES)
        name = f"{first} {last}"
        index_str = str(i + 1).zfill(3)
        email = (
            f"{first.lower()}.{last.lower()}.{index_str}"
            f"@test-coffeechat.example"
        )
        num_domains = random.randint(2, max_domains)
        selected = random.sample(domain_list, num_domains)
        attendees.append(
            {"name": name, "email": email, "domains": selected}
        )
    return attendees


def main() -> None:
    """Entry point: parse CLI args, generate and write JSON."""
    parser = argparse.ArgumentParser(
        description="Generate test attendee data for Anda's Coffee Chat Matcher."
    )
    parser.add_argument(
        "output_path",
        nargs="?",
        default="test_attendees.json",
        help="Path to write the JSON output (default: test_attendees.json)",
    )
    parser.add_argument(
        "--domains",
        type=str,
        default=None,
        help="Comma-separated domain names (e.g. 'AI,Security,Cloud')",
    )
    args = parser.parse_args()

    custom_domains: list[str] | None = None
    if args.domains is not None:
        custom_domains = [
            d.strip() for d in args.domains.split(",") if d.strip()
        ]

    attendees = generate_attendees(domains=custom_domains)
    with open(args.output_path, "w", encoding="utf-8") as f:
        json.dump(attendees, f, indent=2, ensure_ascii=False)

    print(f"Generated {len(attendees)} attendees -> {args.output_path}")


if __name__ == "__main__":
    main()
