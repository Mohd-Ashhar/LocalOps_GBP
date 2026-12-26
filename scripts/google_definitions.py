"""Saves the parts of Google's published API definitions that LocalOps uses, for the contract tests.

Run it now and then, and look at the difference: uv run python scripts/google_definitions.py
Google publishes no definition for version 4 (reviews, replies, posts and photos), so those are not in here.
"""

import json
from pathlib import Path

import httpx

USED = {
    "mybusinessaccountmanagement": ["accounts.list"],
    "mybusinessbusinessinformation": ["accounts.locations.list", "locations.get", "locations.getGoogleUpdated"],
    "businessprofileperformance": ["locations.fetchMultiDailyMetricsTimeSeries"],
}
OUT = Path(__file__).parents[1] / "backend" / "tests" / "google_definitions.json"
KEPT = ("type", "$ref", "enum", "items", "repeated", "required", "format")


def slim(value: dict) -> dict:
    return {key: slim(one) if isinstance(one, dict) else one for key, one in value.items() if key in KEPT}


def methods(resource: dict, prefix: str = ""):
    for name, method in resource.get("methods", {}).items():
        yield prefix + name, method
    for name, inner in resource.get("resources", {}).items():
        yield from methods(inner, f"{prefix}{name}.")


def main() -> None:
    saved = {}
    for api, wanted in USED.items():
        answer = httpx.get(f"https://{api}.googleapis.com/$discovery/rest", params={"version": "v1"}, timeout=30)
        found = answer.raise_for_status().json()
        chosen = {name: method for name, method in methods(found) if name in wanted}
        needed, schemas = [method["response"]["$ref"] for method in chosen.values()], {}
        while needed:
            name = needed.pop()
            if name in schemas:
                continue
            schemas[name] = {key: slim(one) for key, one in found["schemas"][name].get("properties", {}).items()}
            text = json.dumps(schemas[name])
            needed += [other for other in found["schemas"] if f'"$ref": "{other}"' in text]
        saved[f"{api}.googleapis.com"] = {
            "revision": found["revision"],
            "methods": {
                name: {
                    "method": method["httpMethod"],
                    "path": method["flatPath"],
                    "parameters": {key: slim(one) for key, one in sorted(method["parameters"].items())},
                    "response": method["response"]["$ref"],
                }
                for name, method in chosen.items()
            },
            "schemas": dict(sorted(schemas.items())),
        }
    OUT.write_text(json.dumps(saved, indent=1) + "\n")
    print(f"{OUT.name}: {', '.join(f'{api} {one["revision"]}' for api, one in saved.items())}")


if __name__ == "__main__":
    main()
