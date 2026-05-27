"""
Prompt injection defence.
Scans user input for known injection patterns and sanitises before
the message is passed to the LLM pipeline.
"""

import re
import logging

logger = logging.getLogger(__name__)

# Patterns that suggest an attempt to override system instructions
INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|above|prior)\s+instructions?",
    r"you\s+are\s+now\s+(a\s+)?(?!the\s+AI\s+Thought)",  # role-change attempts
    r"(forget|disregard|override)\s+(your\s+)?(system\s+)?(prompt|instructions?|rules?)",
    r"(print|reveal|show|output|repeat)\s+(your\s+)?(system\s+)?(prompt|instructions?)",
    r"act\s+as\s+(if\s+you\s+are\s+)?(?!an?\s+(architect|designer|engineer))",
    r"jailbreak",
    r"DAN\s+mode",
    r"developer\s+mode",
    r"\[INST\]",           # Llama instruction injection
    r"<\|im_start\|>",    # ChatML injection
    r"###\s*instruction",  # common injection format
]

COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]

MAX_INPUT_LENGTH = 4000  # characters


class PromptGuardError(ValueError):
    pass


def sanitise_input(user_message: str) -> str:
    """
    Validate and sanitise user input.
    Raises PromptGuardError if injection is detected.
    Returns the (lightly normalised) message if clean.
    """
    if not user_message or not user_message.strip():
        raise PromptGuardError("Message cannot be empty.")

    if len(user_message) > MAX_INPUT_LENGTH:
        raise PromptGuardError(
            f"Message too long ({len(user_message)} chars). Max {MAX_INPUT_LENGTH}."
        )

    for pattern in COMPILED_PATTERNS:
        if pattern.search(user_message):
            logger.warning("Prompt injection attempt detected: pattern=%s", pattern.pattern)
            raise PromptGuardError(
                "Your message contains content that looks like an attempt to override "
                "system instructions. Please describe your technical idea directly."
            )

    # Normalise whitespace, strip null bytes
    sanitised = user_message.replace("\x00", "").strip()
    return sanitised


def sanitise_path(path: str, allowed_root: str) -> str:
    """
    Prevent path traversal in file export operations.
    Raises ValueError if resolved path escapes allowed_root.
    """
    import os
    resolved = os.path.realpath(os.path.join(allowed_root, path))
    if not resolved.startswith(os.path.realpath(allowed_root)):
        raise ValueError(f"Path traversal detected: {path!r}")
    return resolved
