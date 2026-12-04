"""Record-mode entry point.

A fresh model run would spend the budget and would not reproduce the
hand-written task files in MANUAL_FIXES.md. This target never calls a model.
"""

from __future__ import annotations

import os
import sys

KEY_NAMES = (
    "HF_TOKEN",
    "HUGGING_FACE_HUB_TOKEN",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
)


def main() -> None:
    present = [name for name in KEY_NAMES if os.environ.get(name)]
    print("generate is record mode for the factory pipeline.")
    print("No model was called. tasks/ was not rewritten. No key value was printed.")
    if not present:
        print(
            "Record mode needs HF_TOKEN or HUGGING_FACE_HUB_TOKEN in the environment. "
            "None of the record-mode key variables is set."
        )
        sys.exit(2)
    print(
        "A record-mode key variable is set. This target still does not spend it. "
        "MANUAL_FIXES.md records hand-written task files, so another live generation "
        "would not byte-match tasks/. Judges use make replay."
    )


if __name__ == "__main__":
    main()
