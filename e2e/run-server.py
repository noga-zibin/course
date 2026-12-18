"""Start the disposable loopback Playwright server."""

import runpy
import sys
from pathlib import Path


config_path = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(config_path.parent))
from game_platform.config import load_config

config = load_config(config_path)
if (config.server.host != "127.0.0.1" or config.firestore.enabled
        or config.data_file.path.resolve().parent != config_path.parent
        or config.master_password != "e2e-test-master"
        or config.auth.google.client_id):
    raise RuntimeError("Expected a disposable loopback configuration")

sys.argv = ["game_platform.main", "--config", str(config_path)]
runpy.run_module("game_platform.main", run_name="__main__")
