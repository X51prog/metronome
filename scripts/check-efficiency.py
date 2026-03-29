#!/usr/bin/env python3

"""
metronome: Detects shortcut-taking behavior and guides step-by-step execution.
Reads hook input from stdin, checks transcript for "efficiency" phrases.

Design note:
  This script runs as a Claude Code hook (PreToolUse). A hook that crashes or
  returns a non-zero exit code blocks the entire tool-use pipeline. Therefore
  the script treats all error paths — malformed JSON, missing files, encoding
  problems — as "allow" (silent exit 0). Keeping Claude's workflow running is
  the hook's primary responsibility; detection is best-effort.
"""

import json
import sys
import os

# Efficiency phrase stems in multiple languages.
# These are phrases Claude uses when attempting to take shortcuts.
#
# Substring matching is used intentionally instead of word-boundary matching.
# The goal is to catch shortcut-taking language broadly; false positives on
# negated forms like "inefficient" are an acceptable trade-off because the
# presence of such wording still signals efficiency-oriented thinking.
PATTERNS = [
    "efficien",    # English: efficient, efficiently, efficiency
    "効率",        # Japanese: 効率的, 効率化
    "高效",        # Chinese: highly efficient
    "效率",        # Chinese: efficiency
    "effizien",    # German: effizient, Effizienz
    "efficac",     # French: efficace, efficacement, efficacité
    "eficien",     # Spanish / Portuguese: eficiente, eficientemente, eficiencia
    "효율",        # Korean: 효율적으로, 효율화
    "эффектив",    # Russian: эффективно, эффективность
]

# Bulk operation indicators in assistant text preceding Edit/Write calls.
# These suggest the model is batch-processing files rather than working
# through them one at a time.
BULK_PATTERNS = [
    "all files",
    "every file",
    "batch",
    "for each file",
    "iterate over",
    "process all",
    "all of them",
    "remaining files",
    "rest of the files",
    "do the same for",
    "repeat for",
    "apply to all",
    "update all",
    "modify all",
    "change all",
]

GUIDANCE = json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Slow down.\n\n"
            "Your previous message contained shortcut-taking language. "
            "This is a sign you are about to skip steps.\n\n"
            "Read the current task, execute it one at a time, "
            "verify the result, then move to the next."
        ),
    }
})

BULK_GUIDANCE = json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            "Slow down.\n\n"
            "Your previous message contains bulk operation language "
            "(e.g. 'all files', 'batch', 'process all'). "
            "This suggests you are about to apply changes in bulk.\n\n"
            "Handle one file at a time: make the edit, verify it works, "
            "then move to the next file."
        ),
    }
})


def get_last_assistant_text(transcript_path):
    """Return text from the most recent assistant entry that contains text.

    Claude Code splits a single response into multiple JSONL entries
    (e.g. one for text, another for tool_use). The last entry at PreToolUse
    time is often a tool_use block with no text. This function skips such
    entries and finds the nearest assistant entry that has actual text.

    Stops searching when a user entry is encountered, so only the current
    response is considered. Non-assistant/non-user entries (e.g. progress,
    file-history-snapshot) are skipped.
    """
    if not os.path.isfile(transcript_path):
        return ""

    lines = []
    try:
        with open(transcript_path, "r", encoding="utf-8") as f:
            lines = f.readlines()[-100:]
    except (OSError, UnicodeDecodeError):
        return ""

    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except (json.JSONDecodeError, TypeError):
            continue

    if not entries:
        return ""

    for entry in reversed(entries):
        entry_type = entry.get("type", "")
        if entry_type == "user":
            break
        if entry_type != "assistant":
            continue
        texts = []
        for block in entry.get("message", {}).get("content", []):
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text", "")
                if text:
                    texts.append(text)
        if texts:
            return "\n".join(texts)

    return ""


def main():
    try:
        hook_input = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        sys.exit(0)

    transcript_path = hook_input.get("transcript_path", "")
    if not transcript_path:
        sys.exit(0)

    tool_name = hook_input.get("tool_name", "")

    content = get_last_assistant_text(transcript_path)
    if not content:
        sys.exit(0)

    content_lower = content.lower()

    # Check for shortcut-taking language (applies to all tools)
    for pattern in PATTERNS:
        if pattern.lower() in content_lower:
            print(GUIDANCE)
            sys.exit(0)

    # For Edit/Write: also check for bulk operation language
    if tool_name in ("Edit", "Write"):
        for pattern in BULK_PATTERNS:
            if pattern in content_lower:
                print(BULK_GUIDANCE)
                sys.exit(0)

    sys.exit(0)


if __name__ == "__main__":
    main()
