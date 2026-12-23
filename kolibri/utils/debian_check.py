import getpass
import os
import sys
from builtins import input
from shutil import rmtree

from .conf import KOLIBRI_HOME
from .server import installation_type


def check_debian_user(noinput=False):
    """
    A user account is selected to run the system service during the initial setup
    of the Debian package installation. This function checks whether the current
    user who tries to run Kolibri is the user account set in the configuration.
    Users are free to choose whether they want to continue as the current user even
    if it is not the user defined in the configuration.
    """
    if noinput:
        return

    # Check if Kolibri is installed through the Kolibri Debian package or kolibri-server
    # Debian package
    install_type = installation_type()
    if install_type not in ["dpkg", "apt"] and not install_type.startswith("kolibri"):
        return

    with open("/etc/kolibri/username", encoding="utf-8") as f:
        kolibri_user = f.read().rstrip()

    current_user = getpass.getuser()

    # If kolibri user does not exist or is the same as the current user, then do not
    # prompt the user with the warning.
    if not kolibri_user or kolibri_user == current_user:
        return

    # If the database file exists in the KOLIBRI_HOME directory, then kolibri was
    # started with the current user before. There is no need to prompt the user
    # with the warning.
    if os.path.exists(os.path.join(KOLIBRI_HOME, "db.sqlite3")):
        return

    sys.stderr.write(
        f"You are running this command as the user '{current_user}', "
        f"but Kolibri was originally installed to run as the user '{kolibri_user}'.\n"
        "This may result in unexpected behavior, "
        "because the two users will each use their own local databases and content.\n\n"
    )
    sys.stderr.write(
        f"If you'd like to run the command as '{kolibri_user}', you can try:\n\n"
        f"    sudo su {kolibri_user} -c '<command>'\n\n"
    )
    cont = input(
        "Alternatively, would you like to continue and "
        f"run the command as '{current_user}'? [y/N] "
    )
    if cont.strip().lower() != "y":
        # Remove the previously created KOLIBRI_HOME directory
        rmtree(KOLIBRI_HOME)
        sys.exit(0)
