from radicalbit_ai_gateway.a2a_proxy.sse import SseDataParser


def test_events_split_at_every_byte_are_reassembled():
    parser = SseDataParser()
    wire = b'data: {"a":\r\ndata: 1}\r\n\r\nevent: x\ndata: two\n\n: comment\n\n'
    out: list[str] = []
    for i in range(len(wire)):
        out += parser.feed(wire[i : i + 1])
    assert out == ['{"a":\n1}', 'two']


def test_a_multibyte_character_split_across_chunks_survives():
    parser = SseDataParser()
    wire = 'data: caffè\n\n'.encode()
    split = wire.index('è'.encode()) + 1
    assert parser.feed(wire[:split]) == []
    assert parser.feed(wire[split:]) == ['caffè']


def test_an_unfinished_event_is_not_returned():
    parser = SseDataParser()
    assert parser.feed(b'data: one\n') == []
    assert parser.feed(b'\n') == ['one']
