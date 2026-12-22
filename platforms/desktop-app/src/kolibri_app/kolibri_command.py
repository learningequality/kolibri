from multiprocessing import freeze_support

from kolibri_app.cli import main

if __name__ == "__main__":
    freeze_support()
    main(prog_name="kolibri")
