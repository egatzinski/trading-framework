from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from http import HTTPStatus

import pytest
from websockets.asyncio.server import serve

from conftest import EXAMPLE_FILE, make_book
from trading_framework.cli import main
from trading_framework.feeds import BinanceFeed, FileReplay, MarketDataSource, parse_depth_message
from trading_framework.feeds.binance import BinanceFeedConfig
from trading_framework.synthetic import SyntheticConfig, generate_books


async def collect(source):
    await source.connect()
    try:
        return [b async for b in source.stream()]
    finally:
        await source.disconnect()


def test_sources_satisfy_protocol(tmp_path):
    assert isinstance(FileReplay(tmp_path / "x"), MarketDataSource)
    assert isinstance(BinanceFeed(), MarketDataSource)


def test_replay_reads_example_file():
    books = asyncio.run(collect(FileReplay(EXAMPLE_FILE)))
    assert len(books) == 93
    assert all(b.symbol == "BTCUSDT" and b.is_valid() for b in books)
    assert books == sorted(books, key=lambda b: b.timestamp)


def test_replay_skips_malformed_lines(tmp_path):
    good = json.dumps(make_book(99, 101).to_dict())
    path = tmp_path / "f.jsonl"
    path.write_text(f'{good}\nnot json\n\n{{"symbol": "X"}}\n{good}\n', encoding="utf-8")
    replay = FileReplay(path)
    assert len(asyncio.run(collect(replay))) == 2
    assert replay.skipped == 2


def test_replay_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        asyncio.run(FileReplay(tmp_path / "missing.jsonl").connect())

    async def stream_without_connect():
        async for _ in FileReplay(EXAMPLE_FILE).stream():
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(stream_without_connect())


def test_parse_binance_partial_depth_payload():
    msg = {"lastUpdateId": 1, "bids": [["100.0", "1.5"]], "asks": [["100.1", "2"]]}
    book = parse_depth_message(msg, "BTCUSDT")
    assert book.best_bid.price == 100.0 and book.best_ask.quantity == 2.0


def test_parse_binance_event_time():
    msg = {"E": 1_704_067_200_000, "b": [["1", "1"]], "a": [["2", "1"]]}
    assert parse_depth_message(msg, "X").timestamp == datetime(2024, 1, 1, tzinfo=UTC)


def test_parse_binance_rejects_missing_sides():
    with pytest.raises(KeyError):
        parse_depth_message({"result": None, "id": 1}, "X")


def test_binance_config():
    cfg = BinanceFeedConfig("BTCUSDT", depth=10, interval_ms=100)
    assert cfg.url.endswith("/btcusdt@depth10@100ms")
    with pytest.raises(ValueError):
        BinanceFeedConfig(depth=7)


def test_synthetic_is_deterministic_and_valid():
    cfg = SyntheticConfig(n=300, seed=11)
    a, b = list(generate_books(cfg)), list(generate_books(cfg))
    assert a == b and len(a) == 300
    assert all(x.is_valid() and len(x.bids) == 5 for x in a)
    assert list(generate_books(SyntheticConfig(n=300, seed=12))) != a


def test_cli_end_to_end(tmp_path, capsys):
    data = tmp_path / "s.jsonl"
    orders = tmp_path / "orders.txt"
    assert main(["generate", "--out", str(data), "-n", "800", "--seed", "1"]) == 0
    assert main(["replay", str(data), "--orders", str(orders)]) == 0
    out = capsys.readouterr().out
    realised = next(line.split()[-1] for line in out.splitlines() if line.startswith("realised"))

    assert main(["pnl", str(orders)]) == 0
    assert capsys.readouterr().out.strip() == realised

    assert main(["backtest", str(data), "--fill", "mid"]) == 0
    table = capsys.readouterr().out
    assert "| rsi(" in table and "| imbalance(" in table


def test_cli_reports_missing_file(tmp_path, capsys):
    assert main(["replay", str(tmp_path / "nope.jsonl"), "--orders", str(tmp_path / "o")]) == 2
    assert "not found" in capsys.readouterr().err


DEPTH_MSG = json.dumps({"bids": [["100", "1"]], "asks": [["101", "1"]]})


async def _with_server(handler, scenario):
    """Run ``scenario(feed)`` against a real local websocket server."""
    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        feed = BinanceFeed(max_retries=2, backoff_s=0.001)
        feed.config = replace(feed.config, base_url=f"ws://127.0.0.1:{port}")
        await feed.connect()
        try:
            return await scenario(feed)
        finally:
            await feed.disconnect()


@pytest.mark.parametrize("close_code", [1000, 1011])
def test_binance_feed_reconnects_after_server_closes(close_code):
    async def one_message_then_close(ws):
        await ws.send(DEPTH_MSG)
        await ws.close(close_code)

    async def take_three(feed):
        stream = feed.stream()
        books = [await anext(stream) for _ in range(3)]
        await stream.aclose()
        return books, feed.reconnects

    books, reconnects = asyncio.run(_with_server(one_message_then_close, take_three))
    assert len(books) == 3 and all(b.is_valid() for b in books)
    assert reconnects == 2


def test_binance_feed_gives_up_after_max_retries():
    async def close_at_once(ws):
        await ws.close()

    async def drain(feed):
        return [b async for b in feed.stream()]

    with pytest.raises(ConnectionError, match="2 reconnect attempts"):
        asyncio.run(_with_server(close_at_once, drain))


def test_binance_feed_stops_after_disconnect():
    async def keep_sending(ws):
        while True:
            await ws.send(DEPTH_MSG)
            await asyncio.sleep(0.001)

    async def disconnect_after_first(feed):
        async for _ in feed.stream():
            await feed.disconnect()
        return feed.reconnects

    async def scenario(feed):
        return await asyncio.wait_for(disconnect_after_first(feed), timeout=5)

    assert asyncio.run(_with_server(keep_sending, scenario)) == 0


def test_refused_connection_is_a_connection_error():
    def refuse(connection, request):
        return connection.respond(HTTPStatus.UNAVAILABLE_FOR_LEGAL_REASONS, "blocked")

    async def scenario():
        async with serve(lambda ws: None, "127.0.0.1", 0, process_request=refuse) as server:
            port = server.sockets[0].getsockname()[1]
            feed = BinanceFeed()
            feed.config = replace(feed.config, base_url=f"ws://127.0.0.1:{port}")
            await feed.connect()

    with pytest.raises(ConnectionError, match="451"):
        asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "exit_code"), [(KeyboardInterrupt, 0), (ConnectionError("feed lost"), 2)]
)
def test_live_prints_summary_when_interrupted(tmp_path, monkeypatch, capsys, error, exit_code):
    async def interrupted_stream(self):
        for book in generate_books(SyntheticConfig(n=50)):
            yield book
        raise error

    async def no_connection(self):
        pass

    monkeypatch.setattr(BinanceFeed, "connect", no_connection)
    monkeypatch.setattr(BinanceFeed, "stream", interrupted_stream)
    record = tmp_path / "rec.jsonl"
    args = ["live", "--orders", str(tmp_path / "o.txt"), "--record", str(record)]
    assert main(args) == exit_code
    out = capsys.readouterr().out
    assert "updates         50" in out
    assert "feed recorded" in out
    assert len(record.read_text(encoding="utf-8").splitlines()) == 50


@pytest.mark.parametrize(
    ("extra", "existing", "exit_code", "kept"),
    [([], "old\n", 2, True), (["--overwrite"], "old\n", 0, False), ([], "", 0, False)],
)
def test_live_only_replaces_a_recording_when_told_to(
    tmp_path, monkeypatch, capsys, extra, existing, exit_code, kept
):
    async def no_connection(self):
        pass

    async def short_stream(self):
        for book in generate_books(SyntheticConfig(n=3)):
            yield book

    monkeypatch.setattr(BinanceFeed, "connect", no_connection)
    monkeypatch.setattr(BinanceFeed, "stream", short_stream)
    record = tmp_path / "rec.jsonl"
    record.write_text(existing, encoding="utf-8")
    args = ["live", "--orders", str(tmp_path / "o.txt"), "--record", str(record), *extra]
    assert main(args) == exit_code
    lines = record.read_text(encoding="utf-8").splitlines()
    if kept:
        assert lines == ["old"]
        assert "--overwrite" in capsys.readouterr().err
    else:
        assert len(lines) == 3


@pytest.mark.parametrize("extra", [[], ["--qty", "0"], ["--rsi-period", "0"]])
def test_failed_live_session_keeps_the_old_recording(tmp_path, monkeypatch, capsys, extra):
    async def refused(self):
        raise ConnectionError("refused")

    monkeypatch.setattr(BinanceFeed, "connect", refused)
    record = tmp_path / "rec.jsonl"
    record.write_text("old\n", encoding="utf-8")
    args = ["live", "--orders", str(tmp_path / "o.txt"), "--record", str(record), "--overwrite"]
    assert main([*args, *extra]) == 2
    assert record.read_text(encoding="utf-8") == "old\n"
    assert "feed recorded" not in capsys.readouterr().out


def test_live_needs_separate_record_and_order_files(tmp_path, capsys):
    same = str(tmp_path / "x")
    assert main(["live", "--orders", same, "--record", same]) == 2
    assert "different files" in capsys.readouterr().err
