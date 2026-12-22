"""Phone numbers of Billo customers.

Stored in E.164 form ("+998931234567"). Uzbek numbers may be typed without
the country code; numbers of other countries must carry their own "+code"
and are never turned into +998.
"""
import re

UZ_CODE = "998"
UZ_LOCAL_LEN = 9  # 93 123 45 67


def normalize_phone(value):
    """Return the E.164 form of ``value`` or ``None`` when it is not a phone."""
    raw = (value or "").strip()
    if not raw:
        return None
    if re.search(r"[^\d\s()+\-.]", raw):
        return None
    plus = raw.startswith("+") or raw.startswith("00")
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("00"):
        digits = digits[2:]
    if plus:
        # International form: keep the country code that was typed.
        if digits.startswith(UZ_CODE):
            return f"+{digits}" if len(digits) == len(UZ_CODE) + UZ_LOCAL_LEN else None
        return f"+{digits}" if 8 <= len(digits) <= 15 else None
    if len(digits) == UZ_LOCAL_LEN:
        return f"+{UZ_CODE}{digits}"
    if len(digits) == len(UZ_CODE) + UZ_LOCAL_LEN and digits.startswith(UZ_CODE):
        return f"+{digits}"
    # Anything else is ambiguous without a country code.
    return None


def format_phone(e164):
    """"+998931234567" -> "+998 93 123 45 67" (other countries unchanged)."""
    if not e164:
        return ""
    if e164.startswith("+" + UZ_CODE) and len(e164) == 13:
        d = e164[4:]
        return f"+998 {d[0:2]} {d[2:5]} {d[5:7]} {d[7:9]}"
    return e164


def mask_phone(e164):
    """"+998901232415" -> "+998 90 ••• 24 15" (design: hidden phone)."""
    if not e164:
        return ""
    if e164.startswith("+" + UZ_CODE) and len(e164) == 13:
        d = e164[4:]
        return f"+998 {d[0:2]} ••• {d[5:7]} {d[7:9]}"
    return f"{e164[:4]} ••• {e164[-4:]}"
