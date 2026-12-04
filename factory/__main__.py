import sys

from factory.mine import main as mine_main
from factory.triage import main as triage_main


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "mine":
        mine_main()
        return
    if command == "triage":
        triage_main()
        return
    print("usage: python -m factory mine|triage", file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    main()
