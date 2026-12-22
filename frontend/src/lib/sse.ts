export interface SSEFrame {
  event: string;
  data: string;
  id?: string;
}

/**
 * Incremental Server-Sent Events parser. Feed decoded text chunks in any size;
 * complete frames are returned as soon as a blank line is seen.
 */
export class SSEParser {
  private buffer = "";
  private dataLines: string[] = [];
  private eventName = "";
  private lastId: string | undefined;

  feed(chunk: string): SSEFrame[] {
    this.buffer += chunk;
    const frames: SSEFrame[] = [];
    let newlineIndex = this.buffer.indexOf("\n");
    while (newlineIndex !== -1) {
      let line = this.buffer.slice(0, newlineIndex);
      this.buffer = this.buffer.slice(newlineIndex + 1);
      if (line.endsWith("\r")) {
        line = line.slice(0, -1);
      }
      const frame = this.processLine(line);
      if (frame) {
        frames.push(frame);
      }
      newlineIndex = this.buffer.indexOf("\n");
    }
    return frames;
  }

  finish(): SSEFrame[] {
    const frames: SSEFrame[] = [];
    if (this.buffer.length > 0) {
      let line = this.buffer;
      this.buffer = "";
      if (line.endsWith("\r")) {
        line = line.slice(0, -1);
      }
      const frame = this.processLine(line);
      if (frame) {
        frames.push(frame);
      }
    }
    const last = this.dispatch();
    if (last) {
      frames.push(last);
    }
    return frames;
  }

  private processLine(line: string): SSEFrame | null {
    if (line === "") {
      return this.dispatch();
    }
    if (line.startsWith(":")) {
      return null;
    }
    const colonIndex = line.indexOf(":");
    let field: string;
    let value: string;
    if (colonIndex === -1) {
      field = line;
      value = "";
    } else {
      field = line.slice(0, colonIndex);
      value = line.slice(colonIndex + 1);
      if (value.startsWith(" ")) {
        value = value.slice(1);
      }
    }
    if (field === "event") {
      this.eventName = value;
    } else if (field === "data") {
      this.dataLines.push(value);
    } else if (field === "id") {
      this.lastId = value;
    }
    return null;
  }

  private dispatch(): SSEFrame | null {
    if (this.dataLines.length === 0) {
      this.eventName = "";
      return null;
    }
    const frame: SSEFrame = {
      event: this.eventName || "message",
      data: this.dataLines.join("\n"),
    };
    if (this.lastId !== undefined) {
      frame.id = this.lastId;
    }
    this.dataLines = [];
    this.eventName = "";
    return frame;
  }
}
