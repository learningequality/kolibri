import fnmatch
import logging
import os
import sqlite3

from django.core.cache import cache

from kolibri.core.content.models import ChannelMetadata
from kolibri.core.discovery.utils.filesystem import enumerate_mounted_disk_partitions
from kolibri.utils.uuids import is_valid_uuid

from .paths import get_content_database_dir_path
from .paths import get_content_database_file_path
from .paths import get_upgrade_content_database_file_path
from .source_db import SourceDB

logger = logging.getLogger(__name__)

CHANNEL_UPDATE_STATS_CACHE_KEY = "CHANNEL_UPDATE_STATS_{}"


def get_channel_ids_for_content_dirs(content_dirs):
    database_dir_paths = [
        get_content_database_dir_path(contentfolder=path) for path in content_dirs
    ]
    channel_ids = set()
    for path in database_dir_paths:
        channel_ids.update(get_channel_ids_for_content_database_dir(path))
    return list(channel_ids)


def get_channel_ids_for_content_database_dir(content_database_dir):
    """
    Returns a list of channel IDs for the channel databases that exist in a content database directory.
    """

    # immediately return an empty list if the content database directory doesn't exist
    if not os.path.isdir(content_database_dir):
        return []

    # get a list of all the database files in the directory, and extract IDs
    db_list = fnmatch.filter(os.listdir(content_database_dir), "*.sqlite3")
    db_names = [db.split(".sqlite3", 1)[0] for db in db_list]

    # determine which database names are valid, and only use those ones
    valid_db_names = [name for name in db_names if is_valid_uuid(name)]
    invalid_db_names = set(db_names) - set(valid_db_names)
    if invalid_db_names:
        logger.warning(
            "Ignoring databases in content database directory '%s' with invalid names: %s",
            content_database_dir,
            invalid_db_names,
        )

    # nonexistent database files are created if we delete the files that have broken symbolic links;
    # empty database files are created if we delete a database file while the server is running and connected to it;
    # here, we delete and exclude such databases to avoid errors when we try to connect to them
    db_files_to_remove = set({})
    for db_name in valid_db_names:
        filename = os.path.join(content_database_dir, f"{db_name}.sqlite3")
        if not os.path.exists(filename) or os.path.getsize(filename) == 0:
            db_files_to_remove.add(db_name)
            os.remove(filename)

    if db_files_to_remove:
        err_msg = (
            "Removing nonexistent or empty databases in content database directory "
            "'{directory}' with IDs: {names}.\nPlease import the channels again."
        )
        logger.warning(
            err_msg.format(directory=content_database_dir, names=db_files_to_remove)
        )
    return list(set(valid_db_names) - set(db_files_to_remove))


def enumerate_content_database_file_paths(content_database_dir):
    full_dir_template = os.path.join(content_database_dir, "{}.sqlite3")
    channel_ids = get_channel_ids_for_content_database_dir(content_database_dir)
    return [full_dir_template.format(f) for f in channel_ids]


def read_channel_metadata_from_db_file(channeldbpath):
    with SourceDB(channeldbpath) as source:
        # Version first: an unrecognised schema must raise SchemaNotFoundError, not
        # the ValueError that reading an absent table would give.
        inferred_schema_version = source.schema_version
        source_channel_metadata = next(
            iter(source.rows("content_channelmetadata")), None
        )
        if source_channel_metadata is None:
            raise ValueError(f"No channel metadata in database file {channeldbpath}")
        source_channel_metadata["inferred_schema_version"] = inferred_schema_version

    # Adds an attribute `root_id` when `root_id` does not exist to match with
    # the latest schema.
    if "root_id" not in source_channel_metadata:
        source_channel_metadata["root_id"] = source_channel_metadata["root_pk"]

    return source_channel_metadata


def read_upgrade_database_version(channel_id, content_dir=None):
    return read_channel_metadata_from_db_file(
        get_upgrade_content_database_file_path(channel_id, contentfolder=content_dir)
    )["version"]


def discard_stale_upgrade_database(channel_id, version, content_dir=None):
    """
    :param version: The version of upgrade database to keep; None keeps none.
    """
    upgrade_path = get_upgrade_content_database_file_path(
        channel_id, contentfolder=content_dir
    )
    if os.path.isfile(upgrade_path) and (
        version is None
        or read_upgrade_database_version(channel_id, content_dir) != version
    ):
        os.remove(upgrade_path)


def is_channel_database_current(channel_id, remote_version, content_dir=None):
    imported_version = (
        ChannelMetadata.objects.filter(id=channel_id)
        .exclude(partial=True)
        .values_list("version", flat=True)
        .first()
    )
    if remote_version is None or imported_version is None:
        return False
    if imported_version != remote_version:
        return imported_version > remote_version
    return os.path.isfile(
        get_content_database_file_path(channel_id, contentfolder=content_dir)
    )


def is_local_database_newer(channel_id, remote_version, content_dir=None):
    path = get_content_database_file_path(channel_id, contentfolder=content_dir)
    return (
        remote_version is not None
        and os.path.isfile(path)
        and read_channel_metadata_from_db_file(path)["version"] > remote_version
    )


def get_channels_for_data_folder(datafolder):
    channels = []
    for path in enumerate_content_database_file_paths(
        get_content_database_dir_path(datafolder)
    ):
        try:
            channel = read_channel_metadata_from_db_file(path)
        except sqlite3.DatabaseError:
            logger.warning(
                "Tried to import channel from database file %s, but the file was corrupted.",
                path,
            )
            continue
        channel_data = {
            "path": path,
            "id": channel["id"],
            "name": channel["name"],
            "description": channel["description"],
            "tagline": channel.get("tagline", ""),
            "thumbnail": channel["thumbnail"],
            "version": channel["version"],
            "root": channel["root_id"],
            "author": channel["author"],
            "last_updated": channel.get("last_updated"),
            "lang_code": channel.get("lang_code"),
            "lang_name": channel.get("lang_name"),
        }
        channels.append(channel_data)
    return channels


# Use this to cache mounted drive information when
# it has already been fetched for querying by drive id
MOUNTED_DRIVES_CACHE_KEY = "mounted_drives_cache_key"


def _read_mounted_drives_with_channel_info():
    drives = enumerate_mounted_disk_partitions()
    for drive in drives.values():
        drive.metadata["channels"] = (
            get_channels_for_data_folder(drive.datafolder) if drive.datafolder else []
        )
    cache.set(MOUNTED_DRIVES_CACHE_KEY, drives, 3600)
    return drives


def get_mounted_drives_with_channel_info():
    return _read_mounted_drives_with_channel_info().values()


def get_mounted_drive_by_id(drive_id):
    drives = cache.get(MOUNTED_DRIVES_CACHE_KEY)
    if drives is None or drives.get(drive_id, None) is None:
        drives = _read_mounted_drives_with_channel_info()
    return drives[drive_id]
