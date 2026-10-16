import logging
import os
import struct
from collections import namedtuple

logger = logging.getLogger(__name__)

ZIM_MAGIC = 0x044D495A
# libzim 7 moved all content into the C namespace and marks it as format 6.1.
NEW_NAMESPACE_VERSION = (6, 1)
CONTENT_NAMESPACE = b"C"
HEADER_FORMAT = "<IHH16sIIQQQQIIQ"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)


class NotZimError(ValueError):
    pass


class UnsupportedZimError(NotZimError):
    pass


class CorruptZimError(ValueError):
    pass


Header = namedtuple(
    "Header",
    [
        "magic",
        "major_version",
        "minor_version",
        "uuid",
        "article_count",
        "cluster_count",
        "url_ptr_pos",
        "title_ptr_pos",
        "cluster_ptr_pos",
        "mime_list_pos",
        "main_page",
        "layout_page",
        "checksum_pos",
    ],
)

DirectoryEntry = namedtuple(
    "DirectoryEntry",
    [
        "mimetype",
        "namespace",
        "cluster_number",
        "blob_number",
        "path",
        "is_redirect",
        "redirect_index",
    ],
)

REDIRECT_MIMETYPE = 0xFFFF
DIR_ENTRY_FIXED_HEADER_FORMAT = "<HBcI"
DIR_ENTRY_FIXED_HEADER_SIZE = struct.calcsize(DIR_ENTRY_FIXED_HEADER_FORMAT)
DIR_ENTRY_ARTICLE_TAIL_FORMAT = "<II"
DIR_ENTRY_ARTICLE_TAIL_SIZE = struct.calcsize(DIR_ENTRY_ARTICLE_TAIL_FORMAT)
DIR_ENTRY_REDIRECT_TAIL_FORMAT = "<I"
DIR_ENTRY_REDIRECT_TAIL_SIZE = struct.calcsize(DIR_ENTRY_REDIRECT_TAIL_FORMAT)
URL_PTR_FORMAT = "<Q"
URL_PTR_SIZE = struct.calcsize(URL_PTR_FORMAT)
CLUSTER_PTR_FORMAT = "<Q"
CLUSTER_PTR_SIZE = struct.calcsize(CLUSTER_PTR_FORMAT)
# https://wiki.openzim.org/wiki/ZIM_file_format#Clusters
# A cluster's first byte: low 4 bits are the compression type, 0x10 marks 8-byte offsets.
COMPRESSION_MASK = 0x0F
COMPRESSION_NONE = 1
EXTENDED_OFFSETS_BIT = 0x10


_ZT_CHUNK_SIZE = 256
MAX_ZT_STRING_SIZE = 64 * 1024


def _read_zt_string(stream):
    chunks = []
    size = 0
    while True:
        start = stream.tell()
        buf = stream.read(_ZT_CHUNK_SIZE)
        if not buf:
            break
        idx = buf.find(b"\x00")
        chunk = buf if idx == -1 else buf[:idx]
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_ZT_STRING_SIZE:
            raise CorruptZimError(
                f"String exceeds {MAX_ZT_STRING_SIZE} bytes; refusing to parse"
            )
        if idx != -1:
            stream.seek(start + idx + 1)
            break
    return b"".join(chunks).decode("utf-8")


def parse_header(buf):
    if len(buf) < HEADER_SIZE:
        raise NotZimError("File too small to contain a ZIM header")
    fields = struct.unpack(HEADER_FORMAT, buf[:HEADER_SIZE])
    if fields[0] != ZIM_MAGIC:
        raise NotZimError(f"ZIM magic mismatch (got 0x{fields[0]:08x})")
    header = Header(*fields)
    if (header.major_version, header.minor_version) < NEW_NAMESPACE_VERSION:
        raise UnsupportedZimError(
            f"Old-namespace ZIM {header.major_version}.{header.minor_version} is not supported"
        )
    return header


class ZimReader:
    """
    Reads directory entries and blob locations from a ZIM file.

    A full path includes the entry's namespace ("C/Dog"); a path does not ("Dog").

    https://wiki.openzim.org/wiki/ZIM_file_format
    """

    MAX_REDIRECT_DEPTH = 5

    def __init__(self, stream):
        self._stream = stream
        self._size = self._stream.seek(0, os.SEEK_END)
        self._stream.seek(0)
        self.header = parse_header(self._read(HEADER_SIZE))
        self._mime_list_cache = None
        self._cluster_info_cache = {}

    def _read(self, size):
        chunks = []
        while size:
            chunk = self._stream.read(size)
            if not chunk:
                break
            chunks.append(chunk)
            size -= len(chunk)
        return b"".join(chunks)

    def _seek(self, offset):
        if offset > self._size:
            raise CorruptZimError(f"Offset {offset} is past the end of the file")
        self._stream.seek(offset)

    def mime_list(self):
        """The file's MIME types, indexed by a directory entry's MIME index."""
        if self._mime_list_cache is None:
            saved_pos = self._stream.tell()
            self._mime_list_cache = self._read_mime_list()
            self._stream.seek(saved_pos)
        return self._mime_list_cache

    def _read_mime_list(self):
        self._seek(self.header.mime_list_pos)
        chunk_size = 4096
        buf = b""
        while b"\x00\x00" not in buf:
            chunk = self._read(chunk_size)
            if not chunk:
                raise CorruptZimError("MIME list not terminated before end of file")
            buf += chunk
            if len(buf) > 1 << 20:
                raise CorruptZimError("MIME list exceeds 1 MiB; refusing to parse")
        parts = buf.split(b"\x00")
        mimes = []
        try:
            for p in parts:
                if p == b"":
                    break
                mimes.append(p.decode("utf-8"))
        except UnicodeDecodeError as e:
            raise CorruptZimError(f"Malformed MIME list: {e}") from e
        return mimes

    def _mimetype_for_index(self, mime_idx):
        mimes = self.mime_list()
        if mime_idx >= len(mimes):
            raise CorruptZimError(
                f"MIME index {mime_idx} out of range (list has {len(mimes)} entries)"
            )
        return mimes[mime_idx]

    def _read_dir_entry_at(self, offset):
        ns_char, _revision, is_redirect, mime_idx, tail = self._read_entry_head(offset)
        if is_redirect:
            redirect_index = tail
            cluster_number = 0
            blob_number = 0
            mimetype = None
        else:
            cluster_number, blob_number = tail
            redirect_index = None
            mimetype = self._mimetype_for_index(mime_idx)
        return DirectoryEntry(
            mimetype=mimetype,
            namespace=ns_char.decode("ascii"),
            cluster_number=cluster_number,
            blob_number=blob_number,
            path=_read_zt_string(self._stream),
            is_redirect=is_redirect,
            redirect_index=redirect_index,
        )

    def _read_entry_head(self, offset):
        self._seek(offset)
        header = self._read(DIR_ENTRY_FIXED_HEADER_SIZE)
        mime_idx, _param_len, ns_char, revision = struct.unpack(
            DIR_ENTRY_FIXED_HEADER_FORMAT, header
        )
        is_redirect = mime_idx == REDIRECT_MIMETYPE
        if is_redirect:
            (redirect_index,) = struct.unpack(
                DIR_ENTRY_REDIRECT_TAIL_FORMAT,
                self._read(DIR_ENTRY_REDIRECT_TAIL_SIZE),
            )
            return ns_char, revision, True, mime_idx, redirect_index
        cluster_blob = struct.unpack(
            DIR_ENTRY_ARTICLE_TAIL_FORMAT,
            self._read(DIR_ENTRY_ARTICLE_TAIL_SIZE),
        )
        return ns_char, revision, False, mime_idx, cluster_blob

    def _read_url_ptr(self, index):
        if index >= self.header.article_count:
            raise CorruptZimError(f"Entry {index} is out of range")
        self._seek(self.header.url_ptr_pos + URL_PTR_SIZE * index)
        (offset,) = struct.unpack(URL_PTR_FORMAT, self._read(URL_PTR_SIZE))
        return offset

    def iter_entries(self, mimetypes):
        """
        (full path, title, mimetype) of each C-namespace article with one of mimetypes.

        Redirects are skipped, as are malformed entries, with a warning.
        """
        for index in range(self.header.article_count):
            try:
                offset = self._read_url_ptr(index)
            except (struct.error, CorruptZimError):
                logger.warning(
                    "Malformed ZIM URL pointer list at entry %d; stopping",
                    index,
                    exc_info=True,
                )
                return
            try:
                ns_char, _rev, is_redirect, mime_idx, _tail = self._read_entry_head(
                    offset
                )
                if is_redirect or ns_char != CONTENT_NAMESPACE:
                    continue
                mimetype = self._mimetype_for_index(mime_idx)
                if mimetype not in mimetypes:
                    continue
                path = _read_zt_string(self._stream)
                title = _read_zt_string(self._stream) or path
            except (struct.error, UnicodeDecodeError, CorruptZimError):
                logger.warning(
                    "Malformed ZIM directory entry %d; skipping", index, exc_info=True
                )
                continue
            yield f"C/{path}", title, mimetype

    def _read_entry_full_path(self, offset):
        ns_char, _rev, _is_redir, _mime, _tail = self._read_entry_head(offset)
        path = _read_zt_string(self._stream)
        return f"{ns_char.decode('ascii')}/{path}"

    def _search_entries(self, full_path):
        lo, hi = 0, self.header.article_count
        while lo < hi:
            mid = (lo + hi) // 2
            entry_offset = self._read_url_ptr(mid)
            entry_full_path = self._read_entry_full_path(entry_offset)
            if entry_full_path == full_path:
                return self._read_dir_entry_at(entry_offset)
            if entry_full_path < full_path:
                lo = mid + 1
            else:
                hi = mid
        return None

    def find_entry(self, full_path):
        """
        The DirectoryEntry at a full path such as "C/Dog", or None if there is none.

        The entry may be a redirect: see follow_redirect.
        """
        try:
            return self._search_entries(full_path)
        except (struct.error, UnicodeDecodeError) as e:
            raise CorruptZimError(f"Malformed directory data: {e}") from e

    def follow_redirect(self, entry):
        """
        The entry a redirect chain ends at, or the entry itself if it isn't a redirect.

        Raises CorruptZimError past MAX_REDIRECT_DEPTH hops.
        """
        depth = 0
        current = entry
        try:
            while current.is_redirect:
                if depth >= self.MAX_REDIRECT_DEPTH:
                    raise CorruptZimError(
                        f"Redirect chain exceeded depth {self.MAX_REDIRECT_DEPTH}"
                    )
                current = self._read_dir_entry_at(
                    self._read_url_ptr(current.redirect_index)
                )
                depth += 1
        except (struct.error, UnicodeDecodeError) as e:
            raise CorruptZimError(f"Malformed redirect data: {e}") from e
        return current

    def _cluster_info(self, cluster_number):
        if cluster_number not in self._cluster_info_cache:
            if cluster_number >= self.header.cluster_count:
                raise CorruptZimError(f"Cluster {cluster_number} is out of range")
            self._seek(self.header.cluster_ptr_pos + CLUSTER_PTR_SIZE * cluster_number)
            (cluster_pos,) = struct.unpack(
                CLUSTER_PTR_FORMAT, self._read(CLUSTER_PTR_SIZE)
            )
            self._seek(cluster_pos)
            (info_byte,) = struct.unpack("<B", self._read(1))
            is_compressed = (info_byte & COMPRESSION_MASK) != COMPRESSION_NONE
            offset_format = "<Q" if info_byte & EXTENDED_OFFSETS_BIT else "<I"
            self._cluster_info_cache[cluster_number] = (
                cluster_pos,
                is_compressed,
                offset_format,
            )
        return self._cluster_info_cache[cluster_number]

    def _read_blob_range(self, entry):
        cluster_pos, is_compressed, offset_format = self._cluster_info(
            entry.cluster_number
        )
        if is_compressed:
            return None
        offset_size = struct.calcsize(offset_format)
        body_pos = cluster_pos + 1
        self._seek(body_pos)
        (table_size,) = struct.unpack(offset_format, self._read(offset_size))
        if (entry.blob_number + 1) * offset_size >= table_size:
            raise CorruptZimError(
                f"Blob {entry.blob_number} is outside the cluster's offset table"
            )
        self._seek(body_pos + offset_size * entry.blob_number)
        start, end = struct.unpack(
            offset_format + offset_format[1], self._read(2 * offset_size)
        )
        if start > end or body_pos + end > min(self.header.checksum_pos, self._size):
            raise CorruptZimError(
                f"Blob {entry.blob_number} has invalid offsets {start}-{end}"
            )
        return body_pos + start, end - start

    def blob_range(self, entry):
        """(offset in the file, size) of an entry's blob, or None if its cluster is compressed."""
        try:
            return self._read_blob_range(entry)
        except struct.error as e:
            raise CorruptZimError(f"Malformed cluster data: {e}") from e
