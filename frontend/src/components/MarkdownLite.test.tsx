import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Citation } from "../api/types";
import { MarkdownLite } from "./MarkdownLite";

const citation: Citation = {
  citation_no: 1,
  chunk_id: "chunk-1",
  document_id: "doc-1",
  document_title: "员工手册",
  locator: "假期政策",
  section: "假期政策",
  page_start: null,
  page_end: null,
  quote: "员工每年享有 10 天带薪年假。",
  score: 0.91,
};

describe("MarkdownLite", () => {
  it("renders headings, lists, code, tables and clickable known citations as safe React nodes", () => {
    const markdown = [
      "## 年假政策",
      "",
      "员工每年享有 **10 天**带薪年假 [1]，详情见 [官网](https://example.com/policy)。",
      "",
      "- 第一项",
      "- 第二项 [9]",
      "",
      "| 类型 | 天数 |",
      "| --- | --- |",
      "| 年假 | 10 |",
      "",
      "```python",
      "print('hello')",
      "```",
      "",
      "<img src=x onerror=alert(1)>",
    ].join("\n");
    const html = renderToStaticMarkup(
      <MarkdownLite content={markdown} citations={[citation]} />,
    );
    expect(html).toContain("md-heading-2");
    expect(html).toContain("<strong>10 天</strong>");
    expect(html).toContain('class="cite-ref"');
    expect(html).toContain('aria-label="查看引用 1"');
    expect(html).not.toContain('aria-label="查看引用 9"');
    expect(html).toContain("[9]");
    expect(html).toContain("https://example.com/policy");
    expect(html).toContain('rel="noreferrer noopener"');
    expect(html).toContain("<table>");
    expect(html).toContain("md-code");
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
    expect(html).not.toContain("<img");
  });

  it("supports ordered lists and blockquotes", () => {
    const html = renderToStaticMarkup(
      <MarkdownLite content={"1. 第一步\n2. 第二步\n\n> 提示内容 [1]" } citations={[citation]} />,
    );
    expect(html).toContain("<ol>");
    expect(html).toContain("<blockquote>");
    expect(html).toContain("cite-ref");
  });
});
