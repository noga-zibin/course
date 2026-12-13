"""Country lookup for the phone login form using a local country-only database."""

from ipaddress import ip_address
import re


def phone_country(database, address: str | None) -> str | None:
    if database is None or not address:
        return None
    try:
        ip = ip_address(address)
    except ValueError:
        return None
    if not ip.is_global or ip.is_multicast:
        return None
    record = database.get(ip) or {}
    country = record.get("country", {}).get("iso_code")
    return country if isinstance(country, str) and re.fullmatch("[A-Z]{2}", country) else None
