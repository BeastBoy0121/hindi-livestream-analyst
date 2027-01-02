import argparse
import asyncio
import logging

import uvicorn

from livestream_analyst.config import load_config
from livestream_analyst.export.excel_exporter import run_export_loop
from livestream_analyst.orchestrator.pipeline_worker import run_pipeline
from livestream_analyst.orchestrator.state_store import StateStore
from livestream_analyst.summarization.entity_extraction import run_entity_extraction_loop
from livestream_analyst.web.app import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def _main(config_path: str) -> None:
    config = load_config(config_path)
    store = StateStore(config.storage.sqlite_path)
    app = create_app(store)
    server = uvicorn.Server(
        uvicorn.Config(app, host=config.web.host, port=config.web.port, log_level="warning")
    )

    try:
        await asyncio.gather(
            run_pipeline(config, store),
            run_export_loop(store, config.export.excel_path, config.export.interval_seconds),
            run_entity_extraction_loop(config, store),
            server.serve(),
        )
    finally:
        store.close()


def run() -> None:
    parser = argparse.ArgumentParser(description="Hindi live-stream understanding pipeline")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()
    asyncio.run(_main(args.config))


if __name__ == "__main__":
    run()
