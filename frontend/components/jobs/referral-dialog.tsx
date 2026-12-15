"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/input";
import { api } from "@/lib/api";
import { gmailUrl, reserveTab, sendTo } from "@/lib/compose";
import { useDecideDraft, useEditDraft, useMailAccount, useMarkSent, useSendApplication } from "@/lib/queries";
import type { Draft, MatchDetail } from "@/lib/types";

type Alumni = { name: string; role: string; contact: string };
const progress = { requested: "Requested", followed_up: "Followed up", replied: "Replied", referred: "Referred", declined: "Declined" };

export function ReferralDialog({ m }: { m: MatchDetail }) {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const draft = [...m.drafts].reverse().find(d => d.kind === "referral" && d.status !== "rejected" && d.status !== "voided");
  const create = useMutation({
    mutationFn: () => api.post<Draft>(`/matches/${m.id}/referral`),
    onSuccess: async () => {
      void qc.invalidateQueries({ queryKey: ["drafts"] });
      await qc.invalidateQueries({ queryKey: ["match", m.id] });
      setOpen(true);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return <Dialog open={open} onOpenChange={setOpen}>
    <Button disabled={create.isPending || (!draft && m.job.legit_status === "suspicious")} onClick={() => draft ? setOpen(true) : create.mutate()}>
      {create.isPending ? "Preparing…" : draft?.status === "sent" ? `Referral · ${progress[draft.referral_status ?? "requested"]}` : "Ask for referral"}
    </Button>
    {open && <DialogContent title={`Referral at ${m.job.company}`} description={m.job.title} className="max-h-[90dvh] max-w-[580px] overflow-y-auto break-words">
      {draft ? <RequestForm key={draft.id + draft.status} draft={draft} company={m.job.company} /> : <p>Couldn’t load the draft. Close and retry.</p>}
    </DialogContent>}
  </Dialog>;
}

function RequestForm({ draft, company }: { draft: Draft; company: string }) {
  const qc = useQueryClient();
  const [to, setTo] = useState(draft.to_email ?? "");
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.email_body);
  const [note, setNote] = useState(draft.linkedin_note);
  const alumni = useQuery({ queryKey: ["referral-alumni", company], queryFn: () => api.get<Alumni[]>(`/campus/alumni?company=${encodeURIComponent(company)}`), enabled: draft.status === "pending" });
  const account = useMailAccount();
  const edit = useEditDraft();
  const decide = useDecideDraft();
  const send = useSendApplication();
  const mark = useMarkSent();
  const track = useMutation({
    mutationFn: (status: string) => api.patch(`/drafts/${draft.id}/referral`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["match", draft.match_id] }),
    onError: (e: Error) => toast.error(e.message),
  });
  const busy = edit.isPending || decide.isPending || send.isPending || mark.isPending;
  const pending = draft.status === "pending";
  const edits = { id: draft.id, to_email: to.trim(), subject, email_body: body, linkedin_note: note };
  const invalid = !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to.trim()) || !subject.trim() || !body.trim();
  const gmail = () => {
    const tab = reserveTab();
    const compose = (d: Draft) => sendTo(tab, gmailUrl({ to: d.to_email, cc: d.cc_email, subject: d.subject, body: d.email_body }));
    if (pending) decide.mutate({ ...edits, decision: "approve" }, { onSuccess: compose, onError: () => tab?.close() });
    else compose(draft);
  };
  return <div className="space-y-4 text-sm">
    {draft.status === "sent" ? <>
      <p>Requested {draft.sent_at && new Date(draft.sent_at).toLocaleDateString()}{to && ` · ${to}`}</p>
      <Field label="Referral progress">
        <select className="w-full rounded-lg border border-border bg-surface p-2" value={draft.referral_status ?? "requested"} disabled={track.isPending} onChange={e => track.mutate(e.target.value)}>
          {Object.entries(progress).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <p className="whitespace-pre-wrap break-words">{body}</p>
    </> : <>
      <a className="block font-medium text-cobalt-text hover:underline" target="_blank" rel="noreferrer" href={`https://www.linkedin.com/search/results/people/?keywords=${encodeURIComponent(company)}`}>Find people at {company} on LinkedIn ↗</a>
      {alumni.data?.map((a, i) => <div key={i} className="break-words">{a.name} · {a.role} · {a.contact} {a.contact?.includes("@") && <Button size="sm" onClick={() => setTo(a.contact)}>Use email</Button>}</div>)}
      {alumni.isError && <p>Alumni lookup unavailable. You can enter an address below.</p>}
      <Field label="Employee email"><Input type="email" maxLength={320} value={to} disabled={!pending || busy} onChange={e => setTo(e.target.value)} /></Field>
      {draft.cc_email && <p>CC · {draft.cc_email}</p>}
      <Field label="Subject"><Input maxLength={300} value={subject} disabled={!pending || busy} onChange={e => setSubject(e.target.value)} /></Field>
      <Field label="Email"><Textarea maxLength={5000} rows={6} value={body} readOnly={!pending || busy} onChange={e => setBody(e.target.value)} /></Field>
      <Field label="LinkedIn message"><Textarea maxLength={600} rows={3} value={note} readOnly={!pending || busy} onChange={e => setNote(e.target.value)} /></Field>
      <p className="text-text-2">Direct email includes your resume. For Gmail, attach it yourself. Sending a referral request won’t mark you as applied.</p>
      <div className="flex flex-wrap gap-2">
        {pending && <Button disabled={busy} onClick={() => edit.mutate(edits, { onSuccess: () => toast.success("Draft saved") })}>Save draft</Button>}
        <Button disabled={busy || !note.trim()} onClick={() => navigator.clipboard.writeText(note).then(() => toast.success("Message copied"), () => toast.error("Select and copy the message manually"))}>Copy LinkedIn message</Button>
        {pending && <Button disabled={busy || !note.trim()} onClick={() => decide.mutate({ ...edits, decision: "approve" })}>Approve for manual sending</Button>}
        <Button disabled={busy || invalid} onClick={gmail}>{pending ? "Approve & open Gmail" : "Open Gmail"}</Button>
        {account.data?.connected && <Button variant="primary" disabled={busy || invalid} onClick={() => send.mutate(pending ? edits : { id: draft.id })}>{pending ? "Approve & send email" : "Send email"}</Button>}
        {!pending && <Button disabled={busy} onClick={() => mark.mutate(draft.id, { onError: e => toast.error(e.message) })}>I sent it myself</Button>}
      </div>
    </>}
  </div>;
}
