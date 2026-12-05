# /// script
# requires-python = ">=3.6"
# dependencies = ["requests==2.27.1", "pip>=20"]
# ///
"""
This module defines functions to install c extensions for all the platforms into
Kolibri.

Usage:
> python build_tools/install_cexts.py --file "requirements/cext.txt" --cache-path ".cext_cache"

It reads the package name and version from requirements/cext.txt file and
installs the package and its dependencies using `pip install` with cache_path as
the cache directory. It installs from PyPi for platforms such as manylinux,
Windows and Piwheels for platforms such as ARM Linux. Please check the
description of the function `parse_package_page` to see the platforms we skip
downloading.

When Kolibri starts, the function `prepend_cext_path` in `env.py` will calculate
the c extension path based on system information and add it to sys.path so
Kolibri can import the c extension.

The cache directory is mainly used to stabilize the installation of c extensions
from Piwheels website for the builds on Buildkite. If the directory of the cache_path
passed into the function is not writable, a folder named `cext_cache` will be
created under the directory where the script runs to store the cache data.
"""

import argparse
import concurrent.futures
import logging
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from urllib.parse import unquote
from urllib.parse import urlparse

import requests

DIST_CEXT = os.path.join(
    os.path.dirname(os.path.realpath(os.path.dirname(__file__))),
    "kolibri",
    "dist",
    "cext",
)
PYPI_DOWNLOAD = "https://pypi.python.org/simple/"
PIWHEEL_DOWNLOAD = "https://www.piwheels.org/simple/"

logger = logging.getLogger(__name__)


LINUX_PLATFORM = re.compile(
    r"^(?:manylinux_(?P<major>\d+)_(?P<minor>\d+)|(?P<legacy>manylinux1|manylinux2010|manylinux2014)|linux)_(?P<arch>.+)$"
)
# PEP 600 aliases
LEGACY_MANYLINUX_GLIBC = {
    "manylinux1": (2, 5),
    "manylinux2010": (2, 12),
    "manylinux2014": (2, 17),
}
BUNDLED_LINUX_ARCHES = {"x86_64", "aarch64", "i686", "armv6l", "armv7l"}


def glibc_version(platform):
    match = LINUX_PLATFORM.match(platform)
    if match and match.group("legacy"):
        return LEGACY_MANYLINUX_GLIBC[match.group("legacy")]
    if match and match.group("major"):
        return (int(match.group("major")), int(match.group("minor")))
    return (0, 0)


def is_bundled(platform, implementation, abi, python_version):
    """
    Bundle only wheels that kolibri.utils.env.prepend_cext_path can load.
    """
    if implementation != "cp":
        return False
    if abi != "abi3" and python_version not in supported_python3_versions:
        return False
    if platform == "win_amd64":
        return True
    match = LINUX_PLATFORM.match(platform)
    return bool(match) and match.group("arch") in BUNDLED_LINUX_ARCHES


def cext_dir(dist_cext, platform, abi, implementation, python_version):
    """
    Mirror the path kolibri.utils.env.prepend_cext_path looks in:
    <abi3|cpXY>/<platform.system()>/<platform.machine()>
    """
    # Cryptography builds for Linux target Python 3.6+ but the only existing
    # build is labeled 3.6 (the lowest version supported).
    # So install abi3 packages into a separate folder to be used across all Python 3 versions.
    # https://cryptography.io/en/latest/faq/#why-are-there-no-wheels-for-my-python3-x-version
    version_dir = abi if abi == "abi3" else implementation + python_version
    if platform == "win_amd64":
        return os.path.join(dist_cext, version_dir, "Windows", "AMD64")
    arch = LINUX_PLATFORM.match(platform).group("arch")
    return os.path.join(dist_cext, version_dir, "Linux", arch)


def run_pip_install(
    path,
    platform,
    version,
    implementation,
    abi,
    name,
    pk_version,
    index_url,
    cache_path,
):
    """
    Install the package and its dependencies according to platform,
    python version, implementation and abi using `pip install` with cache_path as
    the cache directory.
    """
    return subprocess.call(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-q",
            # Skip the self-check's unprimed /simple/pip/ GET; its torn read
            # only warns.
            "--disable-pip-version-check",
            "-t",
            path,
            "--platform",
            platform,
            "--python-version",
            version,
            "--implementation",
            implementation,
            "--abi",
            abi,
            "-i",
            index_url,
            "--cache-dir",
            cache_path,
            "--only-binary=:all:",
            "--no-deps",
            f"{name}=={pk_version}",
        ]
    )


DEFAULT_MAX_WORKERS = 8


def build_install_tasks(package_name, package_version, index_url, info, cache_path):
    """
    Turn the parsed wheel infos for a package into install task descriptors.
    Pure data transformation — does no I/O — so the tasks can be collected
    across packages and indexes and then installed concurrently.
    """
    tasks = []
    for item in info:
        tasks.append(
            {
                "package_name": package_name,
                "package_version": package_version,
                "index_url": index_url,
                "platform": item["platform"],
                "implementation": item["implementation"],
                "python_version": item["version"],
                "abi": item["abi"],
                "cache_path": cache_path,
            }
        )
    return tasks


def install_one(task):
    """
    Install a single wheel target. Raises RuntimeError on a fatal (PyPI)
    failure; a tolerated (Piwheels) failure is ignored.
    """
    abi = task["abi"]
    implementation = task["implementation"]
    python_version = task["python_version"]
    platform = task["platform"]
    package_name = task["package_name"]
    package_version = task["package_version"]
    index_url = task["index_url"]
    cache_path = task["cache_path"]

    filename = f"{package_name}-{package_version}-{abi}-{platform}"
    package_path = cext_dir(DIST_CEXT, platform, abi, implementation, python_version)

    logger.info("Installing package %s...", filename)
    # Install the package using pip with cache_path as the cache directory
    install_return = run_pip_install(
        package_path,
        platform,
        python_version,
        implementation,
        abi,
        package_name,
        package_version,
        index_url,
        cache_path,
    )

    if install_return == 1:
        if index_url == PYPI_DOWNLOAD:
            raise RuntimeError(f"Installation failed for package {filename}.")
        # Ignore Piwheels installation failure because the website is not always
        # stable. Nothing was installed, so there is no dist-info to clean up.
        return

    # Clean up .dist-info folders
    if os.path.isdir(package_path):
        for folder in os.listdir(package_path):
            if folder.endswith(".dist-info"):
                shutil.rmtree(os.path.join(package_path, folder))


def run_installs(tasks, max_workers=DEFAULT_MAX_WORKERS):
    """
    Install all collected wheel tasks concurrently. Each task is an independent,
    network-bound `pip install` into its own target directory, so a thread pool
    overlaps the downloads. A fatal (PyPI) failure aborts the build.
    """
    # pip writes a cache entry's headers and body as separate files, so pips
    # revalidating one stale index page together can pair new headers with the
    # old body (IncompleteRead). One install per (package, index) refreshes
    # each page before the rest read it.
    primers = []
    rest = []
    seen = set()
    for task in tasks:
        key = (task["package_name"], task["index_url"])
        (rest if key in seen else primers).append(task)
        seen.add(key)

    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        for batch in (primers, rest):
            futures = [executor.submit(install_one, task) for task in batch]
            for future in concurrent.futures.as_completed(futures):
                try:
                    future.result()
                except RuntimeError as e:
                    errors.append(str(e))
    if errors:
        sys.exit("\n" + "\n".join(errors) + "\n")


supported_python3_versions = ["38", "39", "310", "311"]


class PackagePageParser(HTMLParser):
    def __init__(self):
        HTMLParser.__init__(self)
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return

        for name, value in attrs:
            if name == "href":
                self.links.append(value)
                break


def parse_package_page(files, pk_version, index_url, cache_path):
    """
    Parse the PYPI and Piwheels links for the package information.
    We are not going to install the packages if they are:
        * not a whl file
        * not the version specified in requirements.txt
        * not a platform that kolibri bundles (see is_bundled)
    Where several glibc builds share an install directory, the lowest wins.
    """

    result = {}
    package_name = None
    for file in files:
        # Skip if not a whl file
        file_name = unquote(os.path.basename(urlparse(file).path))
        if not file_name.endswith("whl"):
            continue

        file_name_chunks = file_name.split("-")

        package_version = file_name_chunks[1]
        package_name = file_name_chunks[0]
        python_version = file_name_chunks[2][2:]
        platform = file_name_chunks[4].split(".")[0]
        implementation = file_name_chunks[2][:2]
        abi = file_name_chunks[3]

        if package_version != pk_version:
            continue
        if not is_bundled(platform, implementation, abi, python_version):
            continue

        target = cext_dir("", platform, abi, implementation, python_version)
        existing = result.get(target)
        if existing and glibc_version(existing["platform"]) <= glibc_version(platform):
            continue
        result[target] = {
            "platform": platform,
            "implementation": implementation,
            "version": python_version,
            "abi": abi,
        }

    if package_name is None:
        return []

    return build_install_tasks(
        package_name, pk_version, index_url, list(result.values()), cache_path
    )


def parse_pypi_and_piwheels(name, pk_version, cache_path, session):
    """
    Collect the install tasks from the pypi and piwheels pages of the package.
    """
    tasks = []
    links = [PYPI_DOWNLOAD, PIWHEEL_DOWNLOAD]
    for link in links:
        url = link + name
        for _ in range(5):
            try:
                r = session.get(url)
                r.raise_for_status()
            except Exception as e:
                logger.info("Error retrieving %s: %s", url, e)
            else:
                if r.status_code == 200:
                    # Got a valid response
                    break

                logger.info(
                    "Unexpected response from %s: %s %s", url, r.status_code, r.reason
                )

            # Clear the response in case this is the last iteration
            r = None

        if r:
            parser = PackagePageParser()
            parser.feed(r.content.decode("utf-8"))
            tasks.extend(parse_package_page(parser.links, pk_version, link, cache_path))
        else:
            sys.exit(f"\nUnable to find package {name} on {link}.\n")
    return tasks


def check_cache_path_writable(cache_path):
    """
    If the defined cache path is not writable, change it to a folder named
    .cext_cache under the current directory where the script runs.
    """
    try:
        os.makedirs(cache_path, exist_ok=True)
        check_file = os.path.join(cache_path, "check.txt")
        with open(check_file, "w") as f:
            f.write("check")
        os.remove(check_file)
        return cache_path
    except OSError:
        sys.exit(
            f"Cache path {cache_path} is not writeable, please ensure that you choose a writable location."
        )


def parse_requirements(requirements_file, cache_path):
    """
    Parse the requirements.txt to get packages' names and versions,
    then install them.
    """
    # pip version needs to be greater than 19.3.1 to run this script
    # see https://github.com/pypa/pip/issues/6070
    pip_version = str(
        subprocess.check_output([sys.executable, "-m", "pip", "--version"])
    )
    pip_version_major = int(str(pip_version).split(".")[0].split("pip")[1].strip())
    if pip_version_major < 20:
        sys.exit(
            "pip version is lower or equal to 19.3.1. Please upgrade the pip version to run this script."
        )

    # Start a requests session to reuse HTTP connections
    session = requests.Session()

    tasks = []
    with open(requirements_file) as f:
        for line in f:
            char_list = line.split("==")
            if len(char_list) == 2:
                # Parse PyPi and Piwheels pages to collect the install tasks for
                # the package according to its name and version
                tasks.extend(
                    parse_pypi_and_piwheels(
                        char_list[0].strip(),
                        char_list[1].strip(),
                        cache_path,
                        session,
                    )
                )
            # Ignore comments
            elif not line.startswith("#"):
                sys.exit(
                    "\nName format in cext.txt is incorrect. Should be 'packageName==packageVersion'.\n"
                )
    return tasks


if __name__ == "__main__":
    # Parsing the requirement.txt file argument
    parser = argparse.ArgumentParser(
        description="Downloading and installing Python C extensions tool."
    )
    parser.add_argument(
        "--file", required=True, help="The name of the requirements.txt"
    )
    parser.add_argument(
        "--cache-path",
        default=".cext_cache",
        help="The path in which pip cache data is stored",
    )
    args = parser.parse_args()
    requirements_file = args.file
    if not os.path.exists(requirements_file):
        sys.exit("Must specify a readable requirements file")
    cache_path = os.path.realpath(args.cache_path)
    check_cache_path_writable(cache_path)
    install_tasks = parse_requirements(requirements_file, cache_path)
    run_installs(install_tasks)
