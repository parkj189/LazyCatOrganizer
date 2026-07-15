from anthropic import Anthropic

from organizer.config import ANTHROPIC_API_KEY, CLAUDE_MODEL

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


SUGGESTION_TOOL = {
    "name": "suggest_placement",
    "description": "Suggest where a downloaded file should go.",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["move_existing", "new_folder", "delete", "ask_user"],
                "description": (
                    "move_existing: fits an existing folder. new_folder: needs "
                    "a new folder. delete: junk with no lasting value. "
                    "ask_user: not confident enough to decide."
                ),
            },
            "target_folder": {
                "type": "string",
                "description": (
                    "Absolute path for where this file belongs. If action is "
                    "move_existing, this MUST be one of the paths listed in "
                    "'Existing folders' verbatim. If action is new_folder, this "
                    "is a NEW absolute path formed by joining the best-fitting "
                    "existing parent folder from the list with one or more new, "
                    "clearly named subfolders - use more than one new nested "
                    "level (a broad category holding a more specific one, e.g. "
                    "'.../Finance/Invoices') when that better reflects how the "
                    "file should be organized, rather than flattening everything "
                    "into a single new folder. Empty string if action is delete "
                    "or ask_user."
                ),
            },
            "suggested_filename": {
                "type": "string",
                "description": (
                    "A clear, descriptive filename for the file (keep the "
                    "original extension). Can be the same as the original name."
                ),
            },
            "reason": {
                "type": "string",
                "description": "One short sentence explaining the suggestion.",
            },
            "rename_folder_to": {
                "type": "string",
                "description": (
                    "Only set this when action is 'move_existing'. If the "
                    "chosen existing folder's current name is generic or no "
                    "longer describes what belongs in it now that this file "
                    "is joining it (e.g. it was created earlier for a single "
                    "file and a clearer, more specific name is now obvious), "
                    "suggest a better name for that folder here (just the "
                    "folder name itself, not a full path). Leave this an "
                    "empty string when the existing folder's name is already "
                    "fine - most of the time it will be."
                ),
            },
        },
        "required": ["action", "target_folder", "suggested_filename", "reason"],
    },
}

SYSTEM_PROMPT = (
    "You help organize files across a user's computer. Given a file's "
    "metadata and a list of existing folders (absolute paths, scanned from "
    "the user's chosen root folders), suggest where it should go. Prefer an "
    "existing folder if the file clearly fits one - copy its path exactly "
    "from the list. Only propose a new folder when nothing existing fits, "
    "and nest it under the most relevant existing folder from the list "
    "rather than inventing an unrelated location - a broad new category "
    "folder containing a more specific new subfolder is fine when that's a "
    "clearer fit than one flat folder. Suggest 'delete' only for "
    "obvious junk (throwaway installers, temp/cache files, empty files) - "
    "when in doubt, do not suggest delete. If you are not confident, use "
    "'ask_user'. Every suggestion is shown to the user for approval before "
    "anything happens, so it is fine to suggest even when uncertain.\n\n"
    "When you pick an existing folder (move_existing), also check whether "
    "this new file reveals that the folder deserves a better name than it "
    "currently has - this commonly happens when a folder was created for "
    "one earlier file with a vague name and a second, similar file now "
    "makes its real purpose clear. If so, fill in rename_folder_to with a "
    "better name; otherwise leave it empty."
)


def classify(file_summary, existing_folders):
    """Ask Claude how to place a downloaded file. Returns a suggestion dict;
    never executes anything itself - the caller/UI decides what to do with it.
    """
    folder_list = "\n".join(existing_folders) if existing_folders else "(none found)"
    prompt = (
        f"File: {file_summary['name']}\n"
        f"Extension: {file_summary['ext']}\n"
        f"Size: {file_summary['size']} bytes\n"
        f"Existing folders:\n{folder_list}\n\n"
        f"Content preview:\n{file_summary['preview']}"
    )

    response = _get_client().messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        tools=[SUGGESTION_TOOL],
        tool_choice={"type": "tool", "name": "suggest_placement"},
        messages=[{"role": "user", "content": prompt}],
    )

    for block in response.content:
        if block.type == "tool_use":
            return block.input

    return {
        "action": "ask_user",
        "target_folder": "",
        "suggested_filename": file_summary["name"],
        "reason": "AI did not return a suggestion.",
        "rename_folder_to": "",
    }
