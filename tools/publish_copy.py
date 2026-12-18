"""Validate live public locale documents. Optionally publish an immutable build snapshot."""
import argparse
import json
from pathlib import Path

from game_platform import i18n, offline_copy
from game_platform.tools.translation_usage import unused


def dictionaries(collection):
    docs = {doc.id[7:]: doc.to_dict() for doc in collection.stream() if doc.id.startswith("locale-")}
    if set(docs) != set(i18n.LOCALE_CODES):
        raise ValueError("Locale list differs from the server contract")
    source = i18n._source("en")
    phrases = docs["en"]["copy"]
    obsolete = unused(source, phrases)
    if any(obsolete):
        raise ValueError(f"Unused messages and phrases: {obsolete}")
    catalogs = {}
    for code, doc in docs.items():
        if set(doc["messages"]) != set(source) or set(doc["copy"]) != set(phrases):
            raise ValueError(f"Incomplete or unexpected keys in {code}")
        i18n.set_catalog(code, doc["messages"], doc["copy"])
        if len(i18n.interface_copy(code)) != len(phrases):
            raise ValueError(f"Invalid phrase keys in {code}")
        catalogs[code] = doc["messages"]
    copy = {key: {code: doc["copy"][key] for code, doc in docs.items() if code != "en"}
            for key in phrases}
    return catalogs, copy


def main():
    from google.cloud import firestore

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    settings = json.loads(args.config.read_text())["firestore"]
    client = firestore.Client(project=settings["project_id"], database=settings["database"])
    namespace = settings["namespace"]
    catalogs, copy = dictionaries(client.collection(namespace + "_app_content"))
    print(f"Validated {len(catalogs)} locales, {len(catalogs['en'])} messages and {len(copy)} phrases")
    if args.publish:
        print(offline_copy.publish(client.collection(namespace + "_offline_copy"), catalogs, copy))


if __name__ == "__main__":
    main()
