"""Manage standing feedback approval for a verified canonical account."""
import argparse
import uuid

import review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=uuid.UUID)
    parser.add_argument("setting", choices=("on", "off"))
    args = parser.parse_args()
    api = review.BugAPI(review.configuration(review.DEFAULT_STATE))
    setting = args.setting == "on"
    result = api.request(f"/admin/report-trust/{args.user_id}?trusted={str(setting).lower()}", method="PUT")
    if result.get("trusted") is not setting:
        raise RuntimeError("Trust update was not confirmed")


if __name__ == "__main__":
    main()
