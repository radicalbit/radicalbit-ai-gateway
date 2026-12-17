"""Incremental SSE parser: feed raw chunks, get complete ``data`` payloads back.

Chunks can split anywhere (mid-line, mid-event, mid-UTF-8 sequence): bytes are
buffered until a full line is available, and data lines until a blank line ends
the event. Only used to *observe* the stream; the raw bytes are relayed untouched.
"""


class SseDataParser:
    def __init__(self) -> None:
        self._buffer = b''
        self._data_lines: list[str] = []

    def feed(self, chunk: bytes) -> list[str]:
        """Return the data payloads of every event completed by this chunk."""
        self._buffer += chunk
        events: list[str] = []
        while True:
            newline = self._buffer.find(b'\n')
            if newline < 0:
                return events
            line = (
                self._buffer[:newline].rstrip(b'\r').decode('utf-8', errors='replace')
            )
            self._buffer = self._buffer[newline + 1 :]
            if line == '':
                if self._data_lines:
                    events.append('\n'.join(self._data_lines))
                    self._data_lines = []
            elif line.startswith('data:'):
                value = line[5:]
                self._data_lines.append(value[1:] if value.startswith(' ') else value)
            # Other fields (event:, id:, retry:) and comments are ignored.
