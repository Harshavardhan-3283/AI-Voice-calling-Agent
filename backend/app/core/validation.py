"""Shared server-side field validators for CRM APIs."""
from __future__ import annotations

import re
from typing import Optional

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
# Accept +country and 10–15 digits
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{8,18}$")


def normalize_email(value: Optional[str], *, required: bool = True) -> Optional[str]:
    email = (value or "").strip().lower()
    if not email:
        if required:
            raise ValueError("Email is required")
        return None
    if not EMAIL_RE.match(email):
        raise ValueError("Enter a valid email address (e.g. name@company.com)")
    return email


def normalize_phone(value: Optional[str], *, required: bool = True) -> Optional[str]:
    phone = (value or "").strip()
    if not phone:
        if required:
            raise ValueError("Phone number is required")
        return None
    digits = re.sub(r"\D", "", phone)
    if phone.startswith("+"):
        if digits.startswith("91") and len(digits) != 12:
            raise ValueError("Indian number with +91 must have 10 digits after +91")
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid phone number (10–15 digits)")
    elif not (
        len(digits) == 10
        or (len(digits) == 11 and digits.startswith("0"))
        or (len(digits) == 12 and digits.startswith("91"))
    ):
        raise ValueError("Enter a 10-digit mobile number or include +country code")
    if not PHONE_RE.match(phone):
        raise ValueError("Enter a valid phone number")
    return phone


def require_non_empty(value: Optional[str], field_name: str = "This field") -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field_name} is required")
    return text


def validate_password_strength(
    password: str,
    *,
    min_len: int = 8,
    require_complexity: bool = False,
    current_password: Optional[str] = None,
) -> None:
    """Enforce password length, character complexity, and non-reuse checks."""
    pwd = (password or "").strip()
    if len(pwd) < min_len:
        raise ValueError(f"Password must be at least {min_len} characters long.")
    if current_password is not None and password == current_password:
        raise ValueError("New password must be different from your current password.")
    if require_complexity:
        classes = sum(
            [
                any(c.isupper() for c in pwd),
                any(c.islower() for c in pwd),
                any(c.isdigit() for c in pwd),
                any(not c.isalnum() for c in pwd),
            ]
        )
        if classes < 3:
            raise ValueError(
                "Password must include at least 3 of: uppercase letters, lowercase letters, numbers, and symbols."
            )
