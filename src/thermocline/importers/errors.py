"""What the importers raise about a file, whichever kind it is."""


class NotAnExport(Exception):
    """The file holds no dive thermocline can import. ``str()`` is for people."""
