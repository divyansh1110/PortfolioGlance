import logging
import os
import sys


class LoggingConfig:
    """Application logging setup."""

    LOG_DIR = "logs"
    LOG_FILE = os.path.join(LOG_DIR, "app.log")
    LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

    @classmethod
    def setup(cls) -> None:
        """
        Configure logger """
        os.makedirs(cls.LOG_DIR, exist_ok=True)
        root = logging.getLogger()
        root.setLevel(logging.DEBUG)
        root.handlers.clear()
        formatter = logging.Formatter(cls.LOG_FORMAT)

        # File handler – all logs to file
        file_handler = logging.FileHandler(cls.LOG_FILE, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

        # Console handler – same level to screen
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

        # Suppress  loggers
        for name in ("httpx", "httpcore", "mcp.client"):
            logging.getLogger(name).setLevel(logging.WARNING)
