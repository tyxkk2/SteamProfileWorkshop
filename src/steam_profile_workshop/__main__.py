"""Allow ``python -m steam_profile_workshop`` to run the CLI."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
