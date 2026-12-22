import os
import sys

if "KOLIBRI_HOME" not in os.environ:
    kolibri_data_dir = os.path.join(sys._MEIPASS, "..", "KOLIBRI_DATA")
    if os.path.isdir(kolibri_data_dir):
        db_file = os.path.join(kolibri_data_dir, "db.sqlite3")
        if os.path.exists(db_file):
            os.environ["KOLIBRI_HOME"] = kolibri_data_dir
