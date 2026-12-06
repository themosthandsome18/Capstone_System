/** The create request: JSON as always without a photo; with one, multipart carrying the same JSON. */
import { createSanitationInspection } from "./sanitationApi";

const payload = { establishment: 1, is_draft: true, notes_prefilled: true, next_due_date: null,
  base_inspection_id: null, findings: "  exact\n  ", checklist_items: [{ requirement_name: "A", is_complied: false, notes: "" }] };
let calls;

beforeEach(() => {
  calls = [];
  global.fetch = jest.fn(async (url, options) => {
    calls.push({ url, options });
    return { ok: true, status: 201, text: async () => '{"id":1}', json: async () => ({ id: 1 }), headers: { get: () => "application/json" } };
  });
});
afterEach(() => { delete global.fetch; });

test("without a photo the request is the same JSON as before", async () => {
  await createSanitationInspection(payload);
  const [{ url, options }] = calls;
  expect(url).toMatch(/\/sanitation\/inspections\/$/);
  expect(options.method).toBe("POST");
  expect(options.headers["Content-Type"]).toBe("application/json");
  expect(options.body).toBe(JSON.stringify(payload));
});

test("with a photo the request is multipart: the same JSON as `payload`, the file as `photo`", async () => {
  const photo = new File(["x"], "visit.jpg", { type: "image/jpeg" });
  await createSanitationInspection(payload, photo);
  const [{ url, options }] = calls;
  expect(url).toMatch(/\/sanitation\/inspections\/$/);
  expect(options.method).toBe("POST");
  expect(options.body).toBeInstanceOf(FormData);
  expect(options.headers).not.toHaveProperty("Content-Type");
  expect([...options.body.keys()]).toEqual(["payload", "photo"]);
  expect(JSON.parse(options.body.get("payload"))).toEqual(payload);
  expect(options.body.get("photo").name).toBe("visit.jpg");
});
