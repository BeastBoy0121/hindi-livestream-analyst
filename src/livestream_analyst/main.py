import argparse

from livestream_analyst.config import load_config


def run() -> None:
    parser = argparse.ArgumentParser(description="Hindi live-stream understanding pipeline")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    config = load_config(args.config)
    raise NotImplementedError(
        f"Pipeline wiring lands in Phase 1 (capture -> {config.whisperlivekit.ws_url} -> store -> web/export)."
    )


if __name__ == "__main__":
    run()
