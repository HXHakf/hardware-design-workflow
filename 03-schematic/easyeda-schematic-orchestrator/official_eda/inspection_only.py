"""A bound reader exposes observations, never the editor's write or ownership methods."""

from .session import OfficialError


class InspectionOnly:
    __slots__ = ("_reader",)

    def __init__(self, page):
        page.restrict_to_inspection()
        self._reader = page

    @property
    def target(self):
        return self._reader.target

    @property
    def writable(self):
        return False

    @property
    def dirty(self):
        return self._reader.dirty

    @property
    def visible(self):
        return self._reader.visible

    def source_body(self):
        return self._reader.source_body()

    def context(self):
        return self._reader.context()

    def _refuse(self, *args, **kwargs):
        raise OfficialError("Inspection-only session. Start a new authorized operation to make changes.")

    authorize_checked = invoke = save = reopen_saved = close_after_readback = _refuse


def _reader_for_checks(view):
    """Internal transport for inventory, netlist, DRC and exports. Promotion stays disabled."""
    return view._reader if isinstance(view, InspectionOnly) else view
