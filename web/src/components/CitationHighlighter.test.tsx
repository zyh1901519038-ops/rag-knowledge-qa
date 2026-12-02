import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CitationDetailCard, CitationText } from "./CitationHighlighter";
import type { CitationItem } from "../types/api";

afterEach(() => {
  cleanup();
});

const SAMPLE_CITATIONS: CitationItem[] = [
  {
    citation_index: 1,
    chunk_id: "c1",
    doc_id: "d1",
    doc_name: "rk3568-linux-driver-troubleshooting.md",
    chunk_index: 2,
    heading_path: "3. I2C 故障排查 > 3.2 NACK 超时",
    page_no: null,
    line_start: 42,
    line_end: 58,
    text: "遇到 ERR_RK3568_I2C_NACK_0x12 时，先检查上拉电阻与 0xFDD60000 寄存器。",
    score: 0.912,
    matched_terms: ["ERR_RK3568_I2C_NACK_0x12", "0xFDD60000"],
  },
];

describe("CitationHighlighter", () => {
  it("renders clickable inline [1] citation capsules and invokes callback", () => {
    const onSelect = vi.fn();
    render(
      <CitationText
        content="请检查 I2C 上拉电阻 [1] 并验证设备树配置 [2]。"
        citations={SAMPLE_CITATIONS}
        activeCitationIndex={null}
        onSelectCitation={onSelect}
      />,
    );

    const capsule1 = screen.getByTestId("citation-capsule-1");
    expect(capsule1.textContent).toBe("[1]");
    fireEvent.click(capsule1);
    expect(onSelect).toHaveBeenCalledWith(1);
  });

  it("renders raw HTML/script payloads safely as text (zero XSS)", () => {
    const { container } = render(
      <CitationText
        content='<script>window.__xss=true</script> 安全文本 [1]'
        citations={SAMPLE_CITATIONS}
        activeCitationIndex={null}
      />,
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<script>window.__xss=true</script>");
  });

  it("highlights matched_terms inside CitationDetailCard", () => {
    const { container } = render(<CitationDetailCard citation={SAMPLE_CITATIONS[0]} />);
    const marks = Array.from(container.querySelectorAll("mark")).map((el) => el.textContent);
    expect(marks).toContain("ERR_RK3568_I2C_NACK_0x12");
    expect(marks).toContain("0xFDD60000");
    expect(screen.getByTestId("citation-detail-card").textContent).toContain("L42-58");
  });
});
