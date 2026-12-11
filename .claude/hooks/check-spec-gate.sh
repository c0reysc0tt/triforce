#!/usr/bin/env bash
set -euo pipefail

INPUT=$(cat)
FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty')

# Always allow edits to specs, docs, markdown, and agent configs
if [[ "$FILE_PATH" =~ (^|/)(specs|\.agents|\.claude|\.opencode)/ ]] || [[ "$FILE_PATH" =~ \.md$ ]]; then
  exit 0
fi

# Block code edits if no tasks.md exists anywhere in specs/
if ! find specs -name "tasks.md" 2>/dev/null | grep -q .; then
  echo "BLOCKED BY SPEC GATE: No specs/<feature>/tasks.md found. Run the TPO spec workflow first." >&2
  exit 2
fi

exit 0
