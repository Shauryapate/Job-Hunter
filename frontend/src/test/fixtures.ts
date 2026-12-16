import type { FactsBank, ResumeOut, StatusOut } from "../api/types";

export function makeFacts(): FactsBank {
  return {
    version: 1,
    contact: {
      name: "Asha Mehta",
      email: "asha.mehta@example.com",
      phone: "+91 90000 00000",
      location: "Pune, India",
      links: [{ id: "link.1", kind: "link", text: "https://example.com/asha" }],
      languages: [{ id: "lang.1", kind: "language", text: "English" }],
    },
    education: [
      {
        id: "edu1",
        institution: "Example Institute of Technology",
        degree: "B.Tech",
        field: "Computer Science",
        start: "2020",
        end: "2024",
        cgpa: "8.5",
        location: "Pune",
      },
    ],
    experience: [
      {
        id: "exp1",
        company: "Acme Analytics",
        title: "Data Intern",
        start: "Jan 2024",
        end: "Jun 2024",
        bullets: [
          {
            id: "exp1.b1",
            kind: "bullet",
            text: "Cut report time by 40% using Python",
            numbers: ["40%"],
            terms: ["Python"],
          },
          {
            id: "exp1.b2",
            kind: "bullet",
            text: "Built dashboards for the sales team",
            numbers: [],
            terms: [],
          },
        ],
      },
    ],
    projects: [
      {
        id: "proj1",
        name: "Invoice Reader",
        subtitle: "PDF to Excel",
        date: "2023",
        tools: [{ id: "proj1.t1", kind: "skill", text: "OpenCV" }],
        bullets: [
          {
            id: "proj1.b1",
            kind: "bullet",
            text: "Reached 92% accuracy on 300 invoices",
            numbers: ["92%", "300"],
            terms: ["OpenCV"],
          },
        ],
      },
    ],
    skills: [
      {
        id: "skill.lang",
        name: "Languages",
        items: [
          { id: "skill.lang.1", kind: "skill", text: "Python" },
          { id: "skill.lang.2", kind: "skill", text: "SQL" },
        ],
      },
    ],
  };
}

export function makeResume(overrides: Partial<ResumeOut> = {}): ResumeOut {
  return {
    id: 1,
    source_filename: "master_resume.pdf",
    status: "parsed",
    is_master: true,
    confirmed_at: null,
    created_at: "2026-01-01T10:00:00Z",
    updated_at: "2026-01-01T10:00:00Z",
    facts: makeFacts(),
    parse_warnings: [],
    ...overrides,
  };
}

export function makeStatus(): StatusOut {
  return {
    providers: {
      groq: { configured: false, calls_today: 0, daily_call_limit: 500 },
      gemini: { configured: true, calls_today: 3, daily_call_limit: 100 },
    },
    resume: { exists: true, confirmed: false },
    version: "0.1.0",
  };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
