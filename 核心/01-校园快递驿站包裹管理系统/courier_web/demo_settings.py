"""Configuration for a disposable, loopback-only classroom demonstration."""
import os
from copy import deepcopy

from .settings import *  # noqa: F403

# Keep demonstration accounts and parcel records separate from normal operation.
os.environ["DB_NAME"] = "courier_final_demo"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "local_demo.sqlite3",
    },
}
LOCAL_DEMO_MODE = True
LOGGING = deepcopy(LOGGING)
LOGGING["handlers"]["business_file"]["filename"] = LOG_DIR / "demo-business.log"
