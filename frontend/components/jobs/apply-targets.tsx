"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Mail, Search } from "lucide-react";

import { Button, buttonClass } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Contact, ContactsOut, Job } from "@/lib/types";
import { cn } from "@/lib/utils";

const ATS_NAMES: [RegExp, string][] = [
  [/greenhouse\.io$/, "Greenhouse"],
  [/lever\.co$/, "Lever"],
  [/ashbyhq\.com$/, "Ashby"],
  [/workable\.com$/, "Workable"],
  [/smartrecruiters\.com$/, "SmartRecruiters"],
  [/myworkdayjobs\.com$/, "Workday"],
];

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
}

/** The label for the link Apply now opens: only the company's own page is called a career page. */
export function careerLinkText(job: Pick<Job, "apply_kind" | "apply_url">): string {
  if (job.apply_kind === "company") return "Apply on company career page";
  if (job.apply_kind === "ats") return "Apply on company career page";
  return "Open job listing";
}

/** Where the link leads, so the student sees the site before clicking. */
export function careerLinkHint(job: Pick<Job, "apply_kind" | "apply_url">): string {
  const host = hostOf(job.apply_url ?? "");
  if (!host) return "";
  const ats = ATS_NAMES.find(([re]) => re.test(host));
  if (job.apply_kind === "ats") return ats ? `Company job board on ${ats[1]} · ${host}` : `Company job board · ${host}`;
  if (job.apply_kind === "company") return `Company site · ${host}`;
  return `${host}. A job board's page, not the company's own`;
}

/** Opens the job's own application page in a new tab. JobPilot never submits an application for the student. */
export function CareerLink({ job, className, size, variant = "secondary" }: { job: Job; className?: string; size?: "sm" | "md" | "lg"; variant?: "primary" | "secondary" }) {
  if (!job.apply_url || job.apply_kind === "none") return null;
  return (
    <a href={job.apply_url} target="_blank" rel="noopener noreferrer" className={cn(buttonClass({ size, variant }), className)} title={careerLinkHint(job)}>
      {careerLinkText(job)} <ArrowUpRight />
    </a>
  );
}

const BASIS_TEXT: Record<Contact["basis"], string> = {
  posting: "Printed on the job posting",
  company_page: "Listed on the company's own site",
  hunter: "Found on public pages (Hunter.io)",
  rejected: "",
};

function Cites({ sources }: { sources: Contact["sources"] }) {
  const links = sources.filter((s) => /^https?:\/\//i.test(s.uri)).slice(0, 2);
  if (!links.length) return null;
  return (
    <>
      {" · "}
      {links.map((s, i) => (
        <span key={s.uri}>
          {i > 0 && ", "}
          <a href={s.uri} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
            {hostOf(s.uri) || "source"}
          </a>
        </span>
      ))}
    </>
  );
}

interface Row {
  email: string;
  who: string;
  basis: Contact["basis"];
  sources: Contact["sources"];
  contact: Contact | null;
}

/**
 * Real, public recruiter addresses for this job, each with where it came from. The posting's own address and any
 * contact found earlier show at once (no lookup); "Find recruiter email" looks again on the company's site and, when
 * configured, Hunter.io. Addresses are never guessed or built from a name pattern.
 */
export function RecruiterEmails({ matchId, job, onUse, enabled = true }: { matchId: string; job: Job; onUse?: (email: string, contact: Contact | null) => void; enabled?: boolean }) {
  const qc = useQueryClient();
  const key = ["contacts", matchId];
  const known = useQuery({ queryKey: key, queryFn: () => api.get<ContactsOut>(`/matches/${matchId}/contacts`), enabled, retry: false });
  const lookup = useMutation({
    mutationFn: () => api.post<ContactsOut>(`/matches/${matchId}/contacts/find`),
    onSuccess: (data) => qc.setQueryData(key, data),
  });
  const contacts = (lookup.data ?? known.data)?.contacts ?? [];

  const rows: Row[] = [];
  if (job.public_recruiter_email) {
    rows.push({ email: job.public_recruiter_email, who: "Recruiter", basis: "posting", sources: job.url ? [{ uri: job.url, last_seen_on: null }] : [], contact: null });
  }
  for (const c of contacts) {
    if (!c.hiring || c.basis === "rejected" || rows.some((r) => r.email === c.email.toLowerCase())) continue;
    const name = [c.first_name, c.last_name].filter(Boolean).join(" ");
    rows.push({ email: c.email, who: [name, c.position].filter(Boolean).join(" · ") || "Hiring inbox", basis: c.basis, sources: c.sources, contact: c });
  }
  const searched = lookup.isSuccess;

  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="eyebrow">Recruiter email</div>
        <Button size="sm" variant="ghost" onClick={() => lookup.mutate()} loading={lookup.isPending}>
          <Search /> {searched ? "Look again" : rows.length ? "Find more" : "Find recruiter email"}
        </Button>
      </div>
      {lookup.isError && <p role="alert" className="text-[13px] text-[var(--error)]">{lookup.error.message}</p>}
      {rows.map((r) => (
        <div key={r.email} className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-card)] border border-border p-2.5 text-[13px]">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 font-medium break-all">
              <Mail className="size-3.5 shrink-0 text-text-3" aria-hidden /> {r.email}
            </div>
            <div className="text-[12px] text-text-3">
              {r.who} · {BASIS_TEXT[r.basis]}
              <Cites sources={r.sources} />
            </div>
          </div>
          {onUse && (
            <Button size="sm" onClick={() => onUse(r.email, r.contact)}>
              Use this email
            </Button>
          )}
        </div>
      ))}
      {!rows.length && !known.isPending && (
        <p className="text-[13px] text-text-2">
          {searched ? "No public recruiter or hiring email found for this job. Apply on the career page instead." : "No public recruiter email known yet. Look again checks the posting and the company's own site."}
        </p>
      )}
    </div>
  );
}
