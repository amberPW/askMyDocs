import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fileKind,
  formatBytes,
  formatCount,
  formatDuration,
  formatRelativeTime,
  formatScore,
} from "./format";

describe("format helpers", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("formats byte sizes and scores for display", () => {
    expect(formatBytes(320)).toBe("320 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(1536 * 1024)).toBe("1.5 MB");
    expect(formatScore(0.876)).toBe("0.88");
    expect(formatScore(Number.NaN)).toBe("—");
    expect(formatDuration(240)).toBe("240 ms");
    expect(formatDuration(1250)).toBe("1.3 s");
  });

  it("derives a compact file kind from a filename", () => {
    expect(fileKind("员工手册.PDF")).toBe("PDF");
    expect(fileKind("no-extension")).toBe("FILE");
    expect(formatCount(12345)).toBe("12,345");
  });

  it("formats relative times around the current clock", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-22T12:00:00Z"));
    expect(formatRelativeTime("2026-12-22T11:59:20Z")).toBe("刚刚");
    expect(formatRelativeTime("2026-12-22T11:45:00Z")).toBe("15 分钟前");
    expect(formatRelativeTime("2026-12-22T08:00:00Z")).toBe("4 小时前");
    expect(formatRelativeTime("2026-12-19T12:00:00Z")).toBe("3 天前");
  });
});
