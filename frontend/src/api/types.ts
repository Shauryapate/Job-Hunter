// Mirrors docs/ARCHITECTURE.md section 7.1 exactly.

export interface Fact {
  id: string;
  kind: string;
  text: string;
}

export interface Bullet extends Fact {
  numbers: string[];
  terms: string[];
}

export interface Contact {
  name: string;
  email: string;
  phone: string;
  location: string;
  links: Fact[];
  languages: Fact[];
}

export interface Education {
  id: string;
  institution: string;
  degree: string;
  field: string;
  start: string;
  end: string;
  cgpa: string;
  location: string;
}

export interface Experience {
  id: string;
  company: string;
  title: string;
  start: string;
  end: string;
  bullets: Bullet[];
}

export interface Project {
  id: string;
  name: string;
  subtitle: string;
  date: string;
  tools: Fact[];
  bullets: Bullet[];
}

export interface SkillGroup {
  id: string;
  name: string;
  items: Fact[];
}

export interface FactsBank {
  version: number;
  contact: Contact;
  education: Education[];
  experience: Experience[];
  projects: Project[];
  skills: SkillGroup[];
}

export type ResumeStatus = "parsed" | "confirmed";

export interface ResumeOut {
  id: number;
  source_filename: string;
  status: ResumeStatus;
  is_master: boolean;
  confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  facts: FactsBank;
  parse_warnings: string[];
}

export interface HealthOut {
  status: string;
  db: string;
  version: string;
}

export interface ProviderStatus {
  configured: boolean;
  calls_today: number;
  daily_call_limit: number;
}

export interface StatusOut {
  providers: { groq: ProviderStatus; gemini: ProviderStatus };
  resume: { exists: boolean; confirmed: boolean };
  version: string;
}
