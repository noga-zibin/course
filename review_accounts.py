"""Shared store review and website test players. The private aliases are bearer credentials.

Use a separate identity namespace so a demo can never authenticate a personal
email account. Only one-way digests of the random aliases belong in Git.
"""
import hashlib
import hmac

# Each group of four can play together at the same starting balance.
_DOT_BALANCES = (0, 10, 100, 500, 1000)
NAMES = {
    "appstore": "App Store Reviewer",
    "playstore": "Play Store Reviewer",
    **{f"dot{i}": f"Dot Tester {i}" for i in range(1, 21)},
}
STARTING_TOKENS = {
    "appstore": 1000,
    "playstore": 1000,
    **{f"dot{i}": _DOT_BALANCES[(i - 1) // 4] for i in range(1, 21)},
}
DOMAIN = "@review.buildplay.fun"
DIGESTS = {
    "appstore": "c5b4e11bc139aca828bf7eb02d69ea662f6b8ff028335a6267d030dabd2a0958",
    "playstore": "7b4bab88d201702b4d0da9eace5db47d1cf7b44492284bc9e49379bcee99758b",
    "dot1": "711d395c87f992f309a188c3204ad6bd4c7e92cfef079f714931fbc7f63c85b8",
    "dot2": "c6ede2e00a653ae2085d319b661d58b38d87fb96c23d7f14fe37768b345e9902",
    "dot3": "bd522818a83a73d422a17d38ac3ec1323a9a5173cb53e0369c682bc9da3f6036",
    "dot4": "3714308888dbdd90d700dcb1772eec1dfe851cfd68c5bf830b9936123fbb019b",
    "dot5": "56adddcbe6da18585f39d589fa784a50a27864886a0ba25e96e4e2f105b0d916",
    "dot6": "1372d63d763d168ed7c5ace01d849a4b89be015a82016972b71e99bb511e6dcb",
    "dot7": "641f82a09a9d0956c9acad3896c537494823a6e0bb53745531e4cdf43d445a39",
    "dot8": "39da2f99beba5ab032240ea480df2f13ab1fb5fc5b43ad779675c17c2a72e7dd",
    "dot9": "f2ccaf1acbd0d366c7fd1e5bb9ab5d2e6406eed9ad106339424047926a1c8f6e",
    "dot10": "69d8f88b63e1a788e3e67313862dc8002af4841b24af62221b6855a88c93f908",
    "dot11": "627d132f1aa1016bf41af4789dbc08f1fd645b05dc22be78b3de813990eea214",
    "dot12": "225f01c20d5117c804bad84265e00442fbfa4feb9bdd1cabb23544a342523595",
    "dot13": "67c13e1c8ab439f0dfc5007030f65bd5952738a741b241499e8d5179f514e4b3",
    "dot14": "cc4edd581254d8472d54b6db21c0bd18cda552a5602d023de2eb9621481e895c",
    "dot15": "adc7b723086eb90c0e227c5040db6e70b4701794265f05f3195d6daccb3fd8c0",
    "dot16": "b8521ef8e13394885d63b55222af1fee2fbee5f5d6c3081815823594d4a590ad",
    "dot17": "4ed111d1d6ff21ba2c8ed90d52d9a83cf15df7facaa358eebe0c0f2b0e47df72",
    "dot18": "f99c18705f7883fa14b7a8d57b07456d7838d5b97c924a1a8c20c7241871dd4e",
    "dot19": "fbdf9fa605901ec3e81e64c268da64aa39e506ba7d0b02644c868ddcc4e9a8c3",
    "dot20": "658c0061f8b84ea6428a38f8a233769664c74b07e70c7d746dec44a09797ab5e",
}


def identify(address: str) -> str | None:
    address = address.strip().lower()
    if not address.endswith(DOMAIN):
        return None
    digest = hashlib.sha256(address.encode()).hexdigest()
    return next((key for key, value in DIGESTS.items() if hmac.compare_digest(value, digest)), None)
