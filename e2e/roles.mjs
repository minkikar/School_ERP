/** The demo sign-ins, read from the project's own .env. The password is never printed. */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const env = readFileSync(fileURLToPath(new URL("../.env", import.meta.url)), "utf8");
export const PASSWORD = /^DEMO_PASSWORD=(.+)$/m.exec(env)?.[1].trim() ?? "";
/** The built app by default. BASE=http://localhost:4300 tests the development server instead. */
export const BASE = process.env.BASE ?? `http://localhost:${/^BUILT_PORT=(.+)$/m.exec(env)?.[1].trim() ?? "4305"}`;
if (!PASSWORD) throw new Error("DEMO_PASSWORD is missing from .env. Run scripts/init-env and the demo seed first.");

const at = (name) => `${name}@nilgiri.example`;
export const ROLES = {
  owner: "owner@satrika.example", support: "support@satrika.example", finance: "finance@satrika.example",
  admin: at("admin"), principal: at("principal"), teacher: at("teacher"), accounts: at("accounts"), hr: at("hr"), exams: at("exams"), library: at("library"), transport: at("transport"),
  reception: at("reception"), hostel: at("hostel"), counsellor: at("counsellor"), stores: at("stores"), parent: at("parent"), student: "student@nilgiri", coral: "admin@coral.example",
};
