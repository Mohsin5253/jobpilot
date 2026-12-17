"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useDecideDraft, useMailAccount, useSendApplication } from "@/lib/queries";
import type { Draft, MatchDetail } from "@/lib/types";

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
      {create.isPending ? "Finding work email…" : draft?.status === "sent" ? `Referral · ${progress[draft.referral_status ?? "requested"]}` : "Ask for referral"}
    </Button>
    {open && <DialogContent title={`Referral at ${m.job.company}`} description={m.job.title} className="max-h-[90dvh] max-w-[580px] overflow-y-auto break-words">
      {draft ? <RequestForm key={draft.id + draft.status} draft={draft} /> : <p>Couldn’t load the draft. Close and retry.</p>}
    </DialogContent>}
  </Dialog>;
}

function RequestForm({ draft }: { draft: Draft }) {
  const qc = useQueryClient();
  const track = useMutation({
    mutationFn: (status: string) => api.patch(`/drafts/${draft.id}/referral`, { status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["match", draft.match_id] }),
    onError: (e: Error) => toast.error(e.message),
  });
  return <div className="space-y-4 text-sm">
    {draft.status === "sent" ? <>
      <p>Requested {draft.sent_at && new Date(draft.sent_at).toLocaleDateString()}{draft.to_email && ` · ${draft.to_email}`}</p>
      <Field label="Referral progress">
        <select className="w-full rounded-lg border border-border bg-surface p-2" value={draft.referral_status ?? "requested"} disabled={track.isPending} onChange={e => track.mutate(e.target.value)}>
          {Object.entries(progress).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <p className="whitespace-pre-wrap break-words">{draft.email_body}</p>
    </> : <ReferralApproval draft={draft} />}
  </div>;
}

export function ReferralApproval({ draft, onDone }: { draft: Draft; onDone?: () => void }) {
  const [confirmation, setConfirmation] = useState("");
  const account = useMailAccount();
  const decide = useDecideDraft();
  const send = useSendApplication();
  const busy = decide.isPending || send.isPending;
  return <div className="space-y-4 p-4 text-sm">
    <p className="break-words">{draft.contact?.first_name} {draft.contact?.last_name} · {draft.to_email ?? "No verified employee email"}</p>
    <p>Type <strong>automate</strong> to approve one referral email to this employee from your connected mailbox, with your tailored resume attached.</p>
    {!account.data?.connected && <p>Connect your mailbox in Settings to send.</p>}
    <Field label="Confirm automation">
      <Input value={confirmation} onChange={e => setConfirmation(e.target.value)} autoComplete="off" />
    </Field>
    <div className="flex flex-wrap gap-2">
      <Button variant="primary" disabled={busy || confirmation.trim().toLowerCase() !== "automate" || !account.data?.connected || !draft.contact || !draft.to_email}
        onClick={() => draft.to_email && send.mutate({ id: draft.id, to_email: draft.to_email, automate: "automate" }, { onSuccess: onDone })}>Automate this referral</Button>
      {draft.status === "pending" && <Button disabled={busy} onClick={() => decide.mutate({ id: draft.id, decision: "reject", reason: "Referral contact declined" }, { onSuccess: onDone })}>Decline</Button>}
    </div>
  </div>;
}
