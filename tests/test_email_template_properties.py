"""Property-based tests for EmailTemplate validation and render_template.

Tests the EmailTemplate Pydantic model validation (subject/body limits,
trimming, rejection of invalid inputs) and the render_template() function
(placeholder substitution completeness, unknown placeholder preservation).

Validates: Requirements 3.4, 3.5, 6.1-6.4
"""

import re
import string

from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from backend.email_service import render_template
from backend.models import EmailTemplate


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# Characters safe for template text — excludes '{' and '}' to avoid
# accidental placeholder-like tokens in the generated content.
_SAFE_CHARS = string.ascii_letters + string.digits + " .,!?:;-\n"

# Regex matching any of the five supported placeholders.
_SUPPORTED_PLACEHOLDER_RE = re.compile(
    r"\{(?:recipient_name|partner_name|partner_email"
    r"|shared_domains|event_name)\}"
)

# Supported placeholder names for building templates.
_PLACEHOLDER_NAMES: list[str] = [
    "recipient_name",
    "partner_name",
    "partner_email",
    "shared_domains",
    "event_name",
]


@st.composite
def _valid_subject_strategy(draw: st.DrawFn) -> str:
    """Generate a valid subject string (1-200 chars, may have whitespace).

    Args:
        draw: Hypothesis draw function.

    Returns:
        str: A subject string that, after trimming, is 1-200 chars.
    """
    core = draw(
        st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=200).filter(
            lambda s: len(s.strip()) > 0
        )
    )
    padding = draw(st.text(alphabet=" \t", min_size=0, max_size=5))
    return padding + core + padding


@st.composite
def _valid_body_strategy(draw: st.DrawFn) -> str:
    """Generate a valid body string (1-5000 chars, may have whitespace).

    Args:
        draw: Hypothesis draw function.

    Returns:
        str: A body string that, after trimming, is 1-5000 chars.
    """
    core = draw(
        st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=5000).filter(
            lambda s: len(s.strip()) > 0
        )
    )
    padding = draw(st.text(alphabet=" \t", min_size=0, max_size=5))
    return padding + core + padding


@st.composite
def _template_with_placeholders_strategy(
    draw: st.DrawFn,
) -> tuple[str, str]:
    """Generate subject/body templates containing supported placeholders.

    Args:
        draw: Hypothesis draw function.

    Returns:
        tuple[str, str]: (subject_template, body_template) with placeholders.
    """
    # Pick which placeholders to include (at least one)
    chosen = draw(
        st.lists(
            st.sampled_from(_PLACEHOLDER_NAMES),
            min_size=1,
            max_size=5,
            unique=True,
        )
    )
    # Build subject with at least one placeholder
    subj_placeholder = draw(st.sampled_from(chosen))
    subject = f"Hello {{{subj_placeholder}}}"

    # Build body with all chosen placeholders
    body_parts = [f"{{{p}}}" for p in chosen]
    filler = draw(
        st.text(alphabet=_SAFE_CHARS, min_size=1, max_size=50).filter(
            lambda s: len(s.strip()) > 0
        )
    )
    body = filler + " " + " ".join(body_parts)

    return subject, body


@st.composite
def _render_inputs_strategy(draw: st.DrawFn) -> dict:
    """Generate valid render_template() input arguments.

    Args:
        draw: Hypothesis draw function.

    Returns:
        dict: Keyword arguments for render_template().
    """
    name_st = st.text(
        alphabet=string.ascii_letters + " ", min_size=1, max_size=50
    ).filter(lambda s: len(s.strip()) > 0)

    email_st = st.from_regex(
        r"[a-z]{1,10}@[a-z]{1,10}\.[a-z]{2,4}", fullmatch=True
    )

    domains_st = st.lists(
        st.text(
            alphabet=string.ascii_letters + "/", min_size=1, max_size=20
        ),
        min_size=0,
        max_size=5,
    )

    subject_tpl, body_tpl = draw(_template_with_placeholders_strategy())

    return {
        "subject_template": subject_tpl,
        "body_template": body_tpl,
        "recipient_name": draw(name_st),
        "partner_name": draw(name_st),
        "partner_email": draw(email_st),
        "shared_domains": draw(domains_st),
        "event_name": draw(name_st),
    }


# ---------------------------------------------------------------------------
# Property 1: Valid subject/body within limits accepted, trimmed values stored
# ---------------------------------------------------------------------------


class TestValidTemplateAccepted:
    """Property 1: Valid subject/body within limits accepted, trimmed.

    **Validates: Requirements 6.1, 6.2**
    """

    @given(subject=_valid_subject_strategy(), body=_valid_body_strategy())
    @settings(max_examples=10)
    def test_valid_subject_body_accepted_and_trimmed(
        self, subject: str, body: str
    ) -> None:
        """It should accept valid subject/body and store trimmed values.

        **Validates: Requirements 6.1, 6.2**
        """
        # Arrange — subject and body are generated with optional padding

        # Act
        template = EmailTemplate(subject=subject, body=body)

        # Assert
        assert template.subject == subject.strip()
        assert template.body == body.strip()
        assert 1 <= len(template.subject) <= 200
        assert 1 <= len(template.body) <= 5000


# ---------------------------------------------------------------------------
# Property 2: Invalid subject/body rejected with ValidationError
# ---------------------------------------------------------------------------


class TestInvalidTemplateRejected:
    """Property 2: Invalid subject/body (empty, too long) rejected.

    **Validates: Requirements 6.3, 6.4**
    """

    @given(body=_valid_body_strategy())
    @settings(max_examples=10)
    def test_empty_subject_rejected(self, body: str) -> None:
        """It should reject an empty subject with ValidationError.

        **Validates: Requirements 6.3**
        """
        # Arrange
        empty_subjects = ["", "   ", "\t\t", " \n "]

        for subj in empty_subjects:
            # Act & Assert
            try:
                EmailTemplate(subject=subj, body=body)
                raise AssertionError(  # noqa: TRY301
                    f"Expected ValidationError for subject={subj!r}"
                )
            except ValidationError:
                pass

    @given(subject=_valid_subject_strategy())
    @settings(max_examples=10)
    def test_empty_body_rejected(self, subject: str) -> None:
        """It should reject an empty body with ValidationError.

        **Validates: Requirements 6.4**
        """
        # Arrange
        empty_bodies = ["", "   ", "\t\t", " \n "]

        for bod in empty_bodies:
            # Act & Assert
            try:
                EmailTemplate(subject=subject, body=bod)
                raise AssertionError(  # noqa: TRY301
                    f"Expected ValidationError for body={bod!r}"
                )
            except ValidationError:
                pass

    @given(
        extra=st.integers(min_value=1, max_value=100),
        body=_valid_body_strategy(),
    )
    @settings(max_examples=10)
    def test_subject_exceeding_200_chars_rejected(
        self, extra: int, body: str
    ) -> None:
        """It should reject a subject exceeding 200 characters.

        **Validates: Requirements 6.3**
        """
        # Arrange
        long_subject = "A" * (200 + extra)

        # Act & Assert
        try:
            EmailTemplate(subject=long_subject, body=body)
            raise AssertionError(
                f"Expected ValidationError for subject length {len(long_subject)}"
            )
        except ValidationError:
            pass

    @given(
        extra=st.integers(min_value=1, max_value=100),
        subject=_valid_subject_strategy(),
    )
    @settings(max_examples=10)
    def test_body_exceeding_5000_chars_rejected(
        self, extra: int, subject: str
    ) -> None:
        """It should reject a body exceeding 5000 characters.

        **Validates: Requirements 6.4**
        """
        # Arrange
        long_body = "B" * (5000 + extra)

        # Act & Assert
        try:
            EmailTemplate(subject=subject, body=long_body)
            raise AssertionError(
                f"Expected ValidationError for body length {len(long_body)}"
            )
        except ValidationError:
            pass


# ---------------------------------------------------------------------------
# Property 3: Rendered output contains no unsubstituted placeholders
# ---------------------------------------------------------------------------


class TestRenderedOutputComplete:
    """Property 3: Rendered output has no unsubstituted placeholders.

    **Validates: Requirements 3.4, 3.5**
    """

    @given(inputs=_render_inputs_strategy())
    @settings(max_examples=10)
    def test_no_supported_placeholders_remain_after_render(
        self, inputs: dict
    ) -> None:
        """It should substitute all supported placeholders in output.

        **Validates: Requirements 3.4**
        """
        # Arrange — inputs generated by strategy

        # Act
        rendered_subject, rendered_body, _ = render_template(**inputs)

        # Assert — no supported placeholder tokens remain
        assert not _SUPPORTED_PLACEHOLDER_RE.search(rendered_subject), (
            f"Unsubstituted placeholder in subject: {rendered_subject!r}"
        )
        assert not _SUPPORTED_PLACEHOLDER_RE.search(rendered_body), (
            f"Unsubstituted placeholder in body: {rendered_body!r}"
        )


# ---------------------------------------------------------------------------
# Property 4: Unknown {placeholder} tokens preserved verbatim
# ---------------------------------------------------------------------------


class TestUnknownPlaceholdersPreserved:
    """Property 4: Unknown {placeholder} tokens preserved verbatim.

    **Validates: Requirements 3.5**
    """

    @given(
        unknown_name=st.text(
            alphabet=string.ascii_lowercase, min_size=1, max_size=20
        ).filter(lambda s: s not in _PLACEHOLDER_NAMES),
        recipient_name=st.text(
            alphabet=string.ascii_letters, min_size=1, max_size=20
        ),
        partner_name=st.text(
            alphabet=string.ascii_letters, min_size=1, max_size=20
        ),
        partner_email=st.from_regex(
            r"[a-z]{1,10}@[a-z]{1,10}\.[a-z]{2,4}", fullmatch=True
        ),
        shared_domains=st.lists(
            st.text(
                alphabet=string.ascii_letters, min_size=1, max_size=10
            ),
            min_size=0,
            max_size=3,
        ),
        event_name=st.text(
            alphabet=string.ascii_letters, min_size=1, max_size=20
        ),
    )
    @settings(max_examples=10)
    def test_unknown_placeholder_preserved_in_subject_and_body(
        self,
        unknown_name: str,
        recipient_name: str,
        partner_name: str,
        partner_email: str,
        shared_domains: list[str],
        event_name: str,
    ) -> None:
        """It should leave unknown {placeholder} tokens unchanged.

        **Validates: Requirements 3.5**
        """
        # Arrange
        unknown_token = "{" + unknown_name + "}"
        subject_tpl = f"Subject with {unknown_token}"
        body_tpl = f"Body with {unknown_token} and {{recipient_name}}"

        # Act
        rendered_subject, rendered_body, _ = render_template(
            subject_template=subject_tpl,
            body_template=body_tpl,
            recipient_name=recipient_name,
            partner_name=partner_name,
            partner_email=partner_email,
            shared_domains=shared_domains,
            event_name=event_name,
        )

        # Assert — unknown token preserved, known token substituted
        assert unknown_token in rendered_subject, (
            f"Unknown token {unknown_token!r} was removed from subject"
        )
        assert unknown_token in rendered_body, (
            f"Unknown token {unknown_token!r} was removed from body"
        )
        assert recipient_name in rendered_body, (
            "Known placeholder {recipient_name} was not substituted"
        )
