"""Entry point: ``python -m runner`` starts the harness on 127.0.0.1:7777."""

from __future__ import annotations

import uvicorn


def main() -> None:
    uvicorn.run("runner.server:app", host="127.0.0.1", port=7777, log_level="info")


if __name__ == "__main__":
    main()
