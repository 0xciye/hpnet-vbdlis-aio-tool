import { describe, expect, it } from "vitest";
import { WORKFLOW_GROUPS } from "./components/Sidebar";
import { FIELD_HELP } from "./lib/fieldHelpTexts";

describe("Unified 4-stage Workflow UI", () => {
  it("contains all 10 tools grouped across 4 stages plus workspace, security, and help", () => {
    const allIds = WORKFLOW_GROUPS.flatMap((g) => g.items.map((i) => i.id));
    expect(allIds).toEqual([
      "workspace",
      "duplicate_parcel",
      "excel_builder",
      "notice_builder",
      "registration_builder",
      "file_generator",
      "hpnet_upload",
      "hpnet_approve",
      "hpnet_download",
      "pdf_cleaner",
      "vbdlis_validation",
      "browsers_security",
      "help",
    ]);
  });

  it("provides non-empty Vietnamese contextual field help tips", () => {
    const entries = Object.entries(FIELD_HELP);
    expect(entries.length).toBeGreaterThanOrEqual(20);
    for (const [key, tip] of entries) {
      expect(tip.trim().length, `empty tip for ${key}`).toBeGreaterThan(20);
    }
  });
});
