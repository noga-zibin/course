"""Shared store review and website test players. The private aliases are bearer credentials.

Use a separate identity namespace so a demo can never authenticate a personal
email account. Only one-way digests of the random aliases belong in Git.
"""
import hashlib
import hmac

# Each group of four can play together at the same starting balance.
_TEST_BALANCES = (0, 10, 100, 500, 1000)
MUSE_KEYS = tuple(f"muse{i}" for i in range(1, 21))
NAMES = {
    "appstore": "App Store Reviewer",
    "playstore": "Play Store Reviewer",
    **{f"dot{i}": f"Dot Tester {i}" for i in range(1, 21)},
    **{f"codex{i}": f"Codex Test Reviewer {i}" for i in range(1, 21)},
}
STARTING_TOKENS = {
    "appstore": 1000,
    "playstore": 1000,
    **{f"dot{i}": _TEST_BALANCES[(i - 1) // 4] for i in range(1, 21)},
    **{f"codex{i}": _TEST_BALANCES[(i - 1) // 4] for i in range(1, 21)},
    **{key: _TEST_BALANCES[(i - 1) // 4] for i, key in enumerate(MUSE_KEYS, 1)},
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
    "muse1": "333faca6ac4b375b64b586eec37f8536175951f49aa3914fb060b2167e07f7f5",
    "muse2": "95276500af2851a003f2e362faf5b17847f6f7a7caba31d3449085d9226b82c2",
    "muse3": "441281d1c2c53b290fe32c670bd5b109ad07b6a22798aee0a500e6f299651f9f",
    "muse4": "5e6cb475efe0ace8d3128a73eeb403513ad2594c48f23ecb2b7fad1ce81dba40",
    "muse5": "c654b04c69f88cc35cf637b02599561edd4a3d7461dd770acd6430b0c4157da2",
    "muse6": "ccd3f72b828ebcbb090a4497ccdfe082da1b47c57cecaa5d19b8607921c52748",
    "muse7": "acfc47e2df0f9cbe416c7c110b38075d23da5948f7913c41a0424ad46a829cd4",
    "muse8": "4711ba74bc4a41da9698def4d4aa401baf29e7142f4ee9c6a53b2e5f0db59b43",
    "muse9": "96e55af3cfd094caa2a4e4ec624f88115592bb69b3edd729e863f1240ca441c0",
    "muse10": "5c8b0573712d0b9f04ca6202653269334f5dcc03994ead3d49cc5bbad2ad9e4c",
    "muse11": "d6fad4884c5a3212f9cdd04392ad50e68c379382663f19071ffb15ca0d9078aa",
    "muse12": "bd5bff05bbf9f90990a790a8cec3a25fe82825dbeed52ee7a02d926f91cae8d0",
    "muse13": "4426da18f4fe34d6f315361869d07ea512b949c4019781e20a03edc25900703b",
    "muse14": "dc36a4b86979f4b6b4e2d205ca394362bfadf50dc946e5b87304353cadf4f1e6",
    "muse15": "c4496f4e615b76362e6cdad8886eb1a3b5dfd40e059ba7d35c234ab5fb6c895f",
    "muse16": "54d24f9cd6f7049c700d2d8ee6db0803ada1150d70414f7e3a7b1d0044328c48",
    "muse17": "f3e168738d2710e478df569f12639d2046613330dd354bcce5a5e90395fc8e7a",
    "muse18": "f689f37ec63ed50260973b3518375e8e6e215b1f6bb9eb336e84b5e8074df056",
    "muse19": "7d825081ddae15bd0f2bcbe89f9ed790fd560094ee41de9103488aee4a0724f2",
    "muse20": "7d140982a1dc999bcccc7ba11ffad548c34904194b2e00f5bea2e863f437be0d",
    "codex1": "04da8e00ec1170aa0fef932249f342a0d70acfecfef5cd9e623bab876164a861",
    "codex2": "180efe28e8b842ca90709eb58cc26a85b5c9e90c76605a967feb2508f5fe0a7f",
    "codex3": "67a806666a8a04c83102becf6a93de4a2d0711f1d187f013fb3f78f3037f3c92",
    "codex4": "4210e5c4b92d37a40091a62bc7b69c37c76216746550ba8dd11cdfc7c9abf612",
    "codex5": "c50ad885a12a3161aa81fac00fcbcd3e6a148578eb82eeb2058a5046eb45761b",
    "codex6": "4d7242dbaa3f132e53397c8fd3b6e2a6bdfa1c50e0a9f6a151ba889588a4c88a",
    "codex7": "658ac68606c74dd18b60cb2253ce467d28bcc28355fc52b56b9def1e08a608d3",
    "codex8": "599665f29316f50a3d0d349c232577d5df8ab432960faefde29047eeb84233ff",
    "codex9": "61cd1c34397a5f35abe629e8f327e005f186009fee7c70601f3ef467f139f1bf",
    "codex10": "86510f8b3528b506531a44f0bfb6f4486c8d5113eb037052acc06ba2a5796fc3",
    "codex11": "6916ae0e875f1b783f59beab7fab0c2f96bdd51c59b0dc6b8187635909918857",
    "codex12": "6d4d15c0486313a3e4072876c0afb7ada1fc8a6e7151a093988ed59605d28760",
    "codex13": "90fe1ceb9927780d647b85af3947bd705e55d5be0ee2d21d2962cbc300e4545b",
    "codex14": "5d75443aade210862683489532f6b82d545418dda5f8f9a8600dea3bfb2724da",
    "codex15": "6c4dbafe49c1406e8adb8ceef4e760d9ca00435e83251ab00dd109cb88c6872e",
    "codex16": "5ed440e353be690c1d7279f42d8fe405846ded89e73344e2d1bf19239195a381",
    "codex17": "5ddddf6dc8e7b44c8a4730f84dc1d3c217da4246dc5abd239c7c94a2f95b5c40",
    "codex18": "963f231c5aa5ab3c6ada47d24641cb7e16142609342fc060681c34fdf6d68591",
    "codex19": "cbbafe6560210a1f896071f82ca17b8307bf6f9177fb843db44612824af71319",
    "codex20": "789629024ed765cd2865bdab7e6584a2baa5165ca2ffc7633022d25779b04c61",
}


def validate_muse_names(names: dict[str, str]) -> dict[str, str]:
    """Validate the public guest names from the server-only review settings document."""
    if (not names.keys() <= set(MUSE_KEYS)
            or any(not isinstance(name, str) or not 1 <= len(name) <= 200 or name != name.strip()
                   for name in names.values())
            or len(set(names.values())) != len(names)):
        raise ValueError("Invalid Muse guest sign-in settings")
    return dict(names)


def identify(address: str) -> str | None:
    address = address.strip().lower()
    if not address.endswith(DOMAIN):
        return None
    digest = hashlib.sha256(address.encode()).hexdigest()
    return next((key for key, value in DIGESTS.items() if hmac.compare_digest(value, digest)), None)
