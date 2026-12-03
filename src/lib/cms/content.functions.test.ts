import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CmsRecord } from "./schema";

const mocks = vi.hoisted(() => ({ record: {} as CmsRecord, signed: vi.fn(), insert: vi.fn() }));
function query() {
  const builder = {
    select: () => builder, eq: () => builder,
    single: async () => ({ data: mocks.record, error: null }),
    insert: (record: unknown) => { mocks.insert(record); return builder; },
  };
  return builder;
}
const client = () => ({ from: query, rpc: async () => ({ data: true, error: null }), storage: { from: () => ({ createSignedUrl: mocks.signed }) } });
vi.mock("@tanstack/react-start", () => ({
  createServerFn: () => {
    let validate: (input: unknown) => unknown = (input) => input;
    const builder = {
      middleware: () => builder,
      inputValidator: (fn: typeof validate) => { validate = fn; return builder; },
      handler: (fn: (input: unknown) => unknown) => (input: { data: unknown }) => fn({ data: validate(input.data), context: { supabase: client() } }),
    };
    return builder;
  },
}));
vi.mock("@/integrations/supabase/auth-middleware", () => ({ requireSupabaseAuth: {} }));
vi.mock("./content.server", () => ({ publicContentClient: () => client(), browserStorageUrl: (url: string) => url }));
import { getPublicDocument, getMemberDocument, saveWebsiteContent } from "./content.functions";

describe("CMS document publication boundaries", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.record = { id: "document", title: "Coffee manual", details: { access_level: "public", file_path: "site_documents/manual.pdf", filename: "manual.pdf" }, is_active: true, display_order: 0, starts_at: null, expires_at: null, updated_at: "2026-12-01T00:00:00Z" };
    mocks.signed.mockResolvedValue({ data: { signedUrl: "https://example.test/manual.pdf" }, error: null });
  });
  it("never signs a members-only document for a public caller", async () => {
    mocks.record.details["access_level"] = "members_only";
    await expect(getPublicDocument({ data: { id: "document" } })).rejects.toThrow("Sign in");
    expect(mocks.signed).not.toHaveBeenCalled();
  });
  it("never signs a draft document", async () => {
    mocks.record.is_active = false;
    await expect(getMemberDocument({ data: { id: "document" } })).rejects.toThrow("unavailable");
    expect(mocks.signed).not.toHaveBeenCalled();
  });
  it("never signs an expired document even for staff", async () => {
    mocks.record.expires_at = "2000-01-01T00:00:00Z";
    await expect(getMemberDocument({ data: { id: "document" } })).rejects.toThrow("unavailable");
    expect(mocks.signed).not.toHaveBeenCalled();
  });
  it("prepares a published public document for download", async () => {
    await expect(getPublicDocument({ data: { id: "document" } })).resolves.toEqual({ url: "https://example.test/manual.pdf" });
    expect(mocks.signed).toHaveBeenCalledWith("site_documents/manual.pdf", 60, { download: "manual.pdf" });
  });
  it("retains a gallery storage path instead of an expired display URL", async () => {
    await saveWebsiteContent({ data: { module: "site_gallery", title: "Coffee training", is_active: true, display_order: 0, details: { image_path: "site_gallery/photo.jpg", image_url: "", caption: "Training", album_name: "Field days", is_homepage_featured: true } } });
    expect(mocks.insert).toHaveBeenCalledWith(expect.objectContaining({ details: expect.objectContaining({ image_path: "site_gallery/photo.jpg", image_url: "" }) }));
  });
});