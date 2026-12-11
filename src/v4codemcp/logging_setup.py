import logging

from .config import LoggingConfig


def configure_logging(config: LoggingConfig) -> None:
    if not config.enabled:
        logging.disable(logging.CRITICAL)
        return
    logging.basicConfig(
        level=getattr(logging, config.level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
