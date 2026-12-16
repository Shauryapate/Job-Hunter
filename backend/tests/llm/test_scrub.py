"""scrub_contact removes emails and phone numbers and nothing else."""

from __future__ import annotations

import pytest

from jobhunter.llm.scrub import scrub_contact


@pytest.mark.parametrize(
    "phone",
    [
        "+91 98765 43210",
        "+91-9876543210",
        "+919876543210",
        "+91 9876543210",
        "+91-98765-43210",
        "09876543210",
        "9876543210",
        "98765 43210",
        "98765-43210",
        "91 98765 43210",
        "919876543210",
        "+1 (555) 123-4567",
        "+44 20 7946 0958",
        "(044) 2345 6789",
        "020 2345 6789",
        "555-123-4567",
    ],
)
def test_phone_numbers_are_masked(phone: str) -> None:
    assert scrub_contact(f"Phone: {phone}, Pune") == "Phone: [phone], Pune"


@pytest.mark.parametrize(
    "email",
    [
        "asha.mehta@example.com",
        "asha.mehta+jobs@example.com",
        "a.b.c@mail.example.co.in",
        "ASHA_M-1@sub.domain.example.org",
        "asha%x@example.io",
    ],
)
def test_emails_are_masked(email: str) -> None:
    assert scrub_contact(f"Mail {email} today") == "Mail [email] today"


@pytest.mark.parametrize(
    "text",
    [
        "Cut latency by 87% for 1,200+ users in 2023",
        "Inference fell from 12s to 1.5s on 152 documents",
        "Python 3.12, PyTorch 2.3.1, CUDA 12.4, scikit-learn 1.5.0",
        "version 10.5.2.1 and v3.12.1",
        "2019 - 2023 and 2019-2023 and Jan 2023 - May 2024",
        "Dated 2023-12-13 at 10:20:30",
        "CGPA 8.9/10, top 10 of 2000, ranked 3 4 5 6",
        "Saved Rs 12,00,000 and $1,500,000 a year",
        "+5% accuracy, +20% recall, -3% loss",
        "F1 0.9876543210 and ratio 98.76543210",
        "Ticket ID 12345, epoch 1500000000",
        "Moved 12/2023, 03/2024",
    ],
)
def test_ordinary_numbers_survive(text: str) -> None:
    assert scrub_contact(text) == text


def test_resume_header_line() -> None:
    line = "Asha Mehta | +91 90000 00000 | asha.mehta@example.com | Pune | 87% skills"
    assert scrub_contact(line) == "Asha Mehta | [phone] | [email] | Pune | 87% skills"


def test_number_after_plus_phone_is_kept() -> None:
    assert scrub_contact("+91 98765 43210 2023") == "[phone] 2023"


def test_phone_at_sentence_end() -> None:
    assert scrub_contact("Call 9876543210.") == "Call [phone]."


def test_several_contacts_in_multiline_text() -> None:
    text = "a@example.com\n+91-9876543210\nb.c@example.org and 09876543210"
    assert scrub_contact(text) == "[email]\n[phone]\n[email] and [phone]"


def test_short_plus_numbers_survive() -> None:
    assert scrub_contact("+12345 points") == "+12345 points"
