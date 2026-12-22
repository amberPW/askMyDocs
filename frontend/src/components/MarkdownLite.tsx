import type { ReactNode } from "react";
import type { Citation } from "../api/types";

interface MarkdownLiteProps {
  content: string;
  citations?: Citation[];
  onCitationClick?: (citationNo: number) => void;
}

const INLINE_PATTERN =
  /(\*\*.+?\*\*|`[^`\n]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|\[\d{1,3}\])/g;

function renderInline(
  text: string,
  citations: Map<number, Citation>,
  onCitationClick: ((citationNo: number) => void) | undefined,
  prefix: string,
): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  // Each call gets its own RegExp instance: a shared global regex would have
  // its cursor reset by the recursive call used for bold text.
  const pattern = new RegExp(INLINE_PATTERN.source, "g");

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    const key = `${prefix}-${index}`;
    index += 1;
    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(
        <strong key={key}>
          {renderInline(token.slice(2, -2), citations, onCitationClick, `${key}-strong`)}
        </strong>,
      );
    } else if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code key={key} className="inline-code">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("[")) {
      const linkMatch = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(token);
      if (linkMatch) {
        nodes.push(
          <a
            key={key}
            href={linkMatch[2]}
            target="_blank"
            rel="noreferrer noopener"
          >
            {linkMatch[1]}
          </a>,
        );
      } else {
        const number = Number(token.slice(1, -1));
        if (Number.isInteger(number) && citations.has(number)) {
          nodes.push(
            <button
              key={key}
              type="button"
              className="cite-ref"
              onClick={() => onCitationClick?.(number)}
              aria-label={`查看引用 ${number}`}
              title={citations.get(number)?.document_title}
            >
              {number}
            </button>,
          );
        } else {
          nodes.push(token);
        }
      }
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

function isTableSeparator(line: string): boolean {
  return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$/.test(line);
}

function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function isBlockStart(lines: string[], index: number): boolean {
  const line = lines[index];
  if (!line || !line.trim()) {
    return true;
  }
  const trimmed = line.trim();
  if (/^```/.test(trimmed) || /^#{1,6}\s+/.test(trimmed)) {
    return true;
  }
  if (/^>\s?/.test(trimmed) || /^[-*+]\s+/.test(trimmed) || /^\d+[.)]\s+/.test(trimmed)) {
    return true;
  }
  if (/^([-*_])(?:\s*\1){2,}$/.test(trimmed)) {
    return true;
  }
  if (trimmed.includes("|") && isTableSeparator(lines[index + 1] ?? "")) {
    return true;
  }
  return false;
}

function renderBlocks(
  content: string,
  citations: Map<number, Citation>,
  onCitationClick: ((citationNo: number) => void) | undefined,
): ReactNode[] {
  const lines = content.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;
  let blockKey = 0;
  const pushBlock = (node: ReactNode) => {
    blocks.push(node);
    blockKey += 1;
  };

  while (index < lines.length) {
    const line = lines[index];
    const trimmed = line.trim();
    if (!trimmed) {
      index += 1;
      continue;
    }

    if (/^```/.test(trimmed)) {
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !/^```/.test(lines[index].trim())) {
        codeLines.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) {
        index += 1;
      }
      pushBlock(
        <pre className="md-code" key={`b-${blockKey}`}>
          <code>{codeLines.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    const headingMatch = /^(#{1,6})\s+(.+?)\s*#*\s*$/.exec(trimmed);
    if (headingMatch) {
      const level = Math.min(headingMatch[1].length, 4);
      pushBlock(
        <h3 className={`md-heading md-heading-${level}`} key={`b-${blockKey}`}>
          {renderInline(headingMatch[2], citations, onCitationClick, `b-${blockKey}`)}
        </h3>,
      );
      index += 1;
      continue;
    }

    if (/^([-*_])(?:\s*\1){2,}$/.test(trimmed)) {
      pushBlock(<hr key={`b-${blockKey}`} />);
      index += 1;
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      const quoteLines: string[] = [];
      while (index < lines.length && /^>\s?/.test(lines[index].trim())) {
        quoteLines.push(lines[index].trim().replace(/^>\s?/, ""));
        index += 1;
      }
      pushBlock(
        <blockquote key={`b-${blockKey}`}>
          {renderInline(quoteLines.join(" "), citations, onCitationClick, `b-${blockKey}`)}
        </blockquote>,
      );
      continue;
    }

    if (/^[-*+]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (index < lines.length) {
        const itemMatch = /^\s*[-*+]\s+(.+)$/.exec(lines[index]);
        if (!itemMatch) {
          break;
        }
        items.push(itemMatch[1]);
        index += 1;
      }
      pushBlock(
        <ul key={`b-${blockKey}`}>
          {items.map((item, itemIndex) => (
            <li key={`b-${blockKey}-${itemIndex}`}>
              {renderInline(item, citations, onCitationClick, `b-${blockKey}-${itemIndex}`)}
            </li>
          ))}
        </ul>,
      );
      continue;
    }

    if (/^\d+[.)]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (index < lines.length) {
        const itemMatch = /^\s*\d+[.)]\s+(.+)$/.exec(lines[index]);
        if (!itemMatch) {
          break;
        }
        items.push(itemMatch[1]);
        index += 1;
      }
      pushBlock(
        <ol key={`b-${blockKey}`}>
          {items.map((item, itemIndex) => (
            <li key={`b-${blockKey}-${itemIndex}`}>
              {renderInline(item, citations, onCitationClick, `b-${blockKey}-${itemIndex}`)}
            </li>
          ))}
        </ol>,
      );
      continue;
    }

    if (trimmed.includes("|") && isTableSeparator(lines[index + 1] ?? "")) {
      const header = splitTableRow(line);
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trim().includes("|")) {
        const cells = splitTableRow(lines[index]);
        rows.push(cells);
        index += 1;
      }
      pushBlock(
        <div className="md-table-wrap" key={`b-${blockKey}`}>
          <table>
            <thead>
              <tr>
                {header.map((cell, cellIndex) => (
                  <th key={`b-${blockKey}-h-${cellIndex}`}>
                    {renderInline(cell, citations, onCitationClick, `b-${blockKey}-h-${cellIndex}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={`b-${blockKey}-r-${rowIndex}`}>
                  {header.map((_, cellIndex) => (
                    <td key={`b-${blockKey}-r-${rowIndex}-${cellIndex}`}>
                      {renderInline(
                        row[cellIndex] ?? "",
                        citations,
                        onCitationClick,
                        `b-${blockKey}-r-${rowIndex}-${cellIndex}`,
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    const paragraphLines: string[] = [];
    while (index < lines.length) {
      if (paragraphLines.length > 0 && isBlockStart(lines, index)) {
        break;
      }
      if (!lines[index].trim()) {
        break;
      }
      paragraphLines.push(lines[index].trim());
      index += 1;
    }
    if (paragraphLines.length === 0) {
      index += 1;
      continue;
    }
    pushBlock(
      <p key={`b-${blockKey}`}>
        {paragraphLines.map((paragraphLine, lineIndex) => (
          <span key={`b-${blockKey}-l-${lineIndex}`}>
            {lineIndex > 0 ? <br /> : null}
            {renderInline(paragraphLine, citations, onCitationClick, `b-${blockKey}-l-${lineIndex}`)}
          </span>
        ))}
      </p>,
    );
  }
  return blocks;
}

export function MarkdownLite({ content, citations = [], onCitationClick }: MarkdownLiteProps) {
  if (!content) {
    return null;
  }
  const citationMap = new Map(citations.map((citation) => [citation.citation_no, citation]));
  return (
    <div className="markdown">
      {renderBlocks(content, citationMap, onCitationClick)}
    </div>
  );
}
