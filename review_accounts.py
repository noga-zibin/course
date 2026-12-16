"""Two shared demo players. The private aliases are bearer credentials.

Use a separate identity namespace so a demo can never authenticate a personal
email account. Only one-way digests of the random aliases belong in Git.
"""
import hashlib
import hmac

NAMES = {"appstore": "App Store Reviewer", "playstore": "Play Store Reviewer"}
DOMAIN = "@review.buildplay.fun"
DIGESTS = {
    "appstore": "c5b4e11bc139aca828bf7eb02d69ea662f6b8ff028335a6267d030dabd2a0958",
    "playstore": "7b4bab88d201702b4d0da9eace5db47d1cf7b44492284bc9e49379bcee99758b",
}


def identify(address: str) -> str | None:
    address = address.strip().lower()
    if not address.endswith(DOMAIN):
        return None
    digest = hashlib.sha256(address.encode()).hexdigest()
    return next((key for key, value in DIGESTS.items() if hmac.compare_digest(value, digest)), None)
