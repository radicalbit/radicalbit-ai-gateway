"""Server-sent events, as the providers' streaming APIs send them."""

from collections.abc import AsyncIterator
import json
import re


async def _sse_lines(chunks: AsyncIterator[str]) -> AsyncIterator[str]:
    """Split on CR, LF or CRLF only. HTTPX's iter_lines also splits on
    Unicode separators that can appear inside JSON strings.
    """
    fragments: list[str] = []
    after_cr = False
    async for chunk in chunks:
        if not chunk:
            continue
        if after_cr:
            chunk = chunk.removeprefix('\n')
        after_cr = chunk.endswith('\r')
        start = 0
        for boundary in re.finditer(r'\r\n?|\n', chunk):
            fragments.append(chunk[start : boundary.start()])
            yield ''.join(fragments)
            fragments.clear()
            start = boundary.end()
        if start < len(chunk):
            fragments.append(chunk[start:])
    if fragments:
        yield ''.join(fragments)


async def iter_sse_events(chunks: AsyncIterator[str]) -> AsyncIterator[tuple[str, str]]:
    """Parse server-sent event text chunks into ``(event, data)`` pairs.

    An event without an ``event:`` field takes its name from the data's
    ``type``, as every Responses and Messages API stream event carries one.
    A ``[DONE]`` terminator, which OpenAI does not send but compatible servers
    may, is skipped.
    """
    event = ''
    data: list[str] = []
    async for line in _sse_lines(chunks):
        if line.startswith('event:'):
            event = line[6:].strip()
        elif line.startswith('data:'):
            data.append(line[5:].removeprefix(' '))
        elif not line and data:
            payload = '\n'.join(data)
            if payload != '[DONE]':
                yield event or str(json.loads(payload).get('type', '')), payload
            event = ''
            data = []
    if data and data != ['[DONE]']:
        payload = '\n'.join(data)
        yield event or str(json.loads(payload).get('type', '')), payload
