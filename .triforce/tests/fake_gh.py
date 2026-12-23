#!/usr/bin/env python3
"""Stand-in for gh in tests. State comes from $FAKE_GH_STATE (JSON); every
call is appended to $FAKE_GH_LOG as {"args": [...], "stdin": "..."}."""

import json
import os
import subprocess
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_GH_STATE"]) as f:
    state = json.load(f)
stdin = "" if sys.stdin.isatty() else sys.stdin.read()
with open(os.environ["FAKE_GH_LOG"], "a") as f:
    f.write(json.dumps({"args": args, "stdin": stdin}) + "\n")


def out(obj):
    print(json.dumps(obj))
    sys.exit(0)


def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)


def save():
    with open(os.environ["FAKE_GH_STATE"], "w") as f:
        json.dump(state, f)


repo = state.get("repo", "owner/app")
head = args[:2]
if head == ["repo", "view"]:
    out({"nameWithOwner": repo})
if head == ["issue", "view"]:
    issue = state.get("issues", {}).get(args[2])
    if issue is None:
        fail(f"no issue {args[2]}")
    out({"number": int(args[2]), "url": f"https://github.com/{repo}/issues/{args[2]}", **issue})
if head == ["project", "item-list"]:
    if state.get("item_list_error"):
        fail(state["item_list_error"])
    items = state.get("items", [])
    print(json.dumps({"items": items}))
    flip = state.get("flip_after_item_list")
    if flip:
        for entry in items:
            number = (entry.get("content") or {}).get("number")
            if str(number) == str(flip.get("issue")):
                entry["status"] = flip.get("status")
        state.pop("flip_after_item_list", None)
        save()
    sys.exit(0)
if head == ["project", "item-add"]:
    url = args[args.index("--url") + 1]
    out({"id": "ITEM_" + url.rsplit("/", 1)[1]})
if head == ["project", "view"]:
    mutate = state.pop("mutate_on_project_view", None)
    if mutate:
        issue = str(mutate.get("issue"))
        if mutate.get("remove"):
            state["items"] = [entry for entry in state.get("items", [])
                              if str((entry.get("content") or {}).get("number")) != issue]
        elif mutate.get("status"):
            for entry in state.get("items", []):
                if str((entry.get("content") or {}).get("number")) == issue:
                    entry["status"] = mutate["status"]
        save()
    out({"id": "PROJECT_ID"})
if head == ["project", "field-list"]:
    out({"fields": state.get("fields", [])})
if head == ["project", "list"]:
    if state.get("no_project_scope"):
        fail("error: your authentication token is missing required scopes [project read:project]")
    out({"projects": state.get("projects", [])})
if head == ["project", "create"]:
    out({"number": 9, "id": "PROJECT_9"})
if head == ["label", "list"]:
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 30
    out(state.get("labels", [])[:limit])
if head == ["label", "create"]:
    name = args[2]
    labels = state.setdefault("labels", [])
    existing = next((lab for lab in labels if str(lab.get("name", "")).lower() == name.lower()), None)
    color = args[args.index("--color") + 1] if "--color" in args else ""
    description = args[args.index("--description") + 1] if "--description" in args else ""
    if state.get("label_create_error") and name.lower() == str(state["label_create_error"]).lower():
        fail(state.get("label_create_error_message", f"label {name} create failed"))
    if state.get("label_create_race") and name.lower() == str(state["label_create_race"]).lower() and "--force" not in args:
        if existing is None:
            labels.append({"name": name, "color": color, "description": description})
            save()
        fail(f"label {name} already exists")
    if existing is not None:
        if "--force" not in args:
            fail(f"label {name} already exists")
        existing["name"] = name
        existing["color"] = color
        existing["description"] = description
        save()
        sys.exit(0)
    labels.append({"name": name, "color": color, "description": description})
    save()
    sys.exit(0)
if head == ["project", "item-edit"]:
    item_id = args[args.index("--id") + 1] if "--id" in args else None
    option_id = args[args.index("--single-select-option-id") + 1] if "--single-select-option-id" in args else ""
    status = option_id[4:] if option_id.startswith("OPT_") else None
    if item_id and status:
        for entry in state.get("items", []):
            if entry.get("id") == item_id:
                entry["status"] = status
                save()
                break
    sys.exit(0)
if head in (["project", "link"], ["pr", "edit"]):
    sys.exit(0)
if head == ["api", "user"]:
    out({"login": "owner"})
if head == ["api", "graphql"]:
    if "workflows" in stdin:
        nodes = state.get("workflows", [{"name": "Item closed", "enabled": True}])
        out({"data": {"user": {"projectV2": {"workflows": {"nodes": nodes}}}}})
    out({"data": {}})
if args and args[0] == "api":
    out({})
if head == ["pr", "list"]:
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 30
    if args[args.index("--state") + 1] == "open":
        prs = state.get("open_prs", [])
        if "--head" in args:
            prs = [pr for pr in prs if pr.get("headRefName") == args[args.index("--head") + 1]]
        out(prs[:limit])
    out(state.get("merged_prs", [])[:limit])
if head == ["pr", "create"]:
    if state.get("pr_create_fails"):
        fail("pull request create failed: network error")
    print(f"https://github.com/{repo}/pull/99")
    sys.exit(0)
if head == ["repo", "clone"]:
    subprocess.run(["git", "clone", "-q", state["template_path"], args[3]], check=True)
    sys.exit(0)
if head == ["pr", "view"]:
    out({"headRefOid": state.get("head", "")})
if head == ["pr", "checks"]:
    print(state.get("checks_output", "build\tpass"))
    sys.exit(state.get("checks_rc", 0))
fail(f"fake gh: unhandled {args}")
