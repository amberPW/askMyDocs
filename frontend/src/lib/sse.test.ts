import { describe, expect, it } from "vitest";
import { SSEParser } from "./sse";

describe("SSEParser", () => {
  it("parses a frame whose JSON payload is split across network chunks", () => {
    const parser = new SSEParser();
    expect(parser.feed('event: message.delta\ndata: {"delta":"你')).toEqual([]);
    expect(parser.feed('好 [1]"}\n')).toEqual([]);
    expect(parser.feed("\n")).toEqual([
      { event: "message.delta", data: '{"delta":"你好 [1]"}' },
    ]);
  });

  it("handles CRLF, comment lines, multiple data lines and two frames in one chunk", () => {
    const parser = new SSEParser();
    const frames = parser.feed(
      ": keep-alive\r\n\r\nevent: ping\r\ndata: one\r\ndata: two\r\n\r\n" +
        'data: {"plain":true}\r\n\r\n',
    );
    expect(frames).toEqual([
      { event: "ping", data: "one\ntwo" },
      { event: "message", data: '{"plain":true}' },
    ]);
  });

  it("resets the event name after each frame and keeps the last id", () => {
    const parser = new SSEParser();
    const frames = parser.feed(
      "id: 7\nevent: run.started\ndata: a\n\ndata: b\n\n",
    );
    expect(frames).toEqual([
      { event: "run.started", data: "a", id: "7" },
      { event: "message", data: "b", id: "7" },
    ]);
  });

  it("flushes a final frame without a trailing blank line on finish", () => {
    const parser = new SSEParser();
    expect(parser.feed('event: run.completed\ndata: {"status":"completed"}')).toEqual([]);
    expect(parser.finish()).toEqual([
      { event: "run.completed", data: '{"status":"completed"}' },
    ]);
    expect(parser.finish()).toEqual([]);
  });

  it("removes only one optional leading space after data:", () => {
    const parser = new SSEParser();
    expect(parser.feed("data:  two spaces\ndata:no-space\n\n")).toEqual([
      { event: "message", data: " two spaces\nno-space" },
    ]);
  });
});
