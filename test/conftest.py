import atexit
import os
import shutil
import tempfile

if not os.environ.get("KOLIBRI_HOME"):
    os.environ["KOLIBRI_HOME"] = os.path.realpath(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, os.environ["KOLIBRI_HOME"], ignore_errors=True)
