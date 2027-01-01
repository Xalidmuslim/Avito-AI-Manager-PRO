"""Run an explicitly requested, redacted live diagnostic."""
import argparse
import json
import os
from .auth import Credentials
from .client import AvitoClient
from .diagnostics import diagnose

def main():
    parser = argparse.ArgumentParser(description="Read-only Avito API capability diagnostic")
    parser.add_argument("--live", action="store_true", help="authorize read-only requests to Avito")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live explicitly to contact Avito")
    try:
        credentials = Credentials(os.environ.get("AVITO_CLIENT_ID", ""), os.environ.get("AVITO_CLIENT_SECRET", ""))
    except ValueError:
        print(json.dumps({"authentication":"not_configured"}))
        return 2
    try:
        report = diagnose(AvitoClient(credentials))
    except Exception:
        # The CLI is a public-log boundary. Never print unexpected tracebacks or response values.
        print(json.dumps({"diagnostic":"unexpected_error"}))
        return 2
    print(json.dumps(report, indent=2))
    return 0 if all(value == "available" for value in report.values()) else 1

if __name__ == "__main__":
    raise SystemExit(main())
