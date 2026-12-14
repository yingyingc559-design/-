import json, os
from ra_engine.base import atomic


def configure(layout, safe):
    layout.prepare()
    p = layout.home / "settings" / "config.json"
    settings = {"network": False, "local_model": False}
    if not p.is_file():
        atomic(p, settings)
    elif not safe:
        settings.update(json.loads(p.read_bytes()))
    os.environ["RA_STATE_DIR"] = str(layout.home / "cache")
    os.environ["RA_NETWORK"] = "1" if not safe and settings["network"] is True else "0"
    os.environ["RA_REMOTE_AI"] = "0"
    os.environ["RA_LOCAL_AI"] = (
        "1" if not safe and settings["local_model"] is True else "0"
    )
    if safe:
        os.environ.update(RA_NO_AI="1", RA_NO_OCR="1")
    return settings
