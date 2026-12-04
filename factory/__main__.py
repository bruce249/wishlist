import sys

from factory.baseline import main as baseline_main
from factory.clarity import main as clarity_main
from factory.demo_gen import main as demo_main
from factory.generate import main as generate_main
from factory.mine import main as mine_main
from factory.replay import main as replay_main
from factory.report import main as report_main
from factory.setup_check import main as setup_check_main
from factory.triage import main as triage_main
from factory.validate import main as validate_main


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    commands = {
        "mine": mine_main,
        "triage": triage_main,
        "clarity": clarity_main,
        "baseline": baseline_main,
        "generate": generate_main,
        "replay": replay_main,
        "validate": validate_main,
        "report": report_main,
        "demo": demo_main,
        "setup-check": setup_check_main,
    }
    if command not in commands:
        names = "|".join(commands)
        print(f"usage: python -m factory {names}", file=sys.stderr)
        sys.exit(2)
    commands[command]()


if __name__ == "__main__":
    main()
