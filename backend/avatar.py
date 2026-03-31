"""Avatar utility module for Anda's Coffee Chat Matcher.

Provides functions to generate avatar pictogram data from attendee names:
- Initials extraction (1-2 uppercase characters)
- Deterministic color derivation from name hash
- Domain-to-emoji mapping for visual display
"""

import hashlib


def get_initials(name: str) -> str:
    """Extract up to 2 uppercase initials from a name.

    Takes the first letter of the first and last words in the name.
    For single-word names, returns just the first letter.

    Args:
        name: The attendee's display name. Must be non-empty after
            stripping whitespace.

    Returns:
        str: 1-2 uppercase characters representing the name's initials.

    Raises:
        ValueError: If name is empty or contains only whitespace.
    """
    stripped = name.strip()
    if not stripped:
        raise ValueError("Name must not be empty")

    parts = stripped.split()
    if len(parts) == 1:
        return parts[0][0].upper()[:2]

    return (parts[0][0] + parts[-1][0]).upper()[:2]


def name_to_color(name: str) -> str:
    """Derive a deterministic hex color string from a name.

    Uses SHA-256 hashing to produce a consistent color for any given
    name. The same name always produces the same color.

    Args:
        name: The attendee's display name. Must be non-empty after
            stripping whitespace.

    Returns:
        str: A 7-character hex color string (e.g. "#A3C4F3").

    Raises:
        ValueError: If name is empty or contains only whitespace.
    """
    stripped = name.strip()
    if not stripped:
        raise ValueError("Name must not be empty")

    digest = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
    return f"#{digest[:6].upper()}"


DOMAIN_EMOJI_MAP: dict[str, str] = {
    "Serverless": "⚡",
    "Conteneurs": "📦",
    "AI/ML": "🤖",
    "Sécurité": "🔒",
    "DevOps & CI/CD": "🔄",
    "Données & analytique": "📊",
    "Community Building": "🤝",
    "Développement de carrière": "🚀",
}
