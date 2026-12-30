import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { type Row, api } from "../lib/api";
import { useAction, useApi } from "../lib/data";
import { ago } from "../lib/format";
import { homeOf, useSession } from "../lib/session";
import { Button, Load, Loading, Notice, Tag, TextLink } from "../ui/basic";
import { type FieldSpec, Form } from "../ui/form";
import { Page, Sheet } from "../ui/page";
import { useToast } from "../ui/feedback";
import { AuthFrame } from "./frame";

const PASSWORD: FieldSpec = { name: "password", label: "New password", kind: "password", required: true, autoComplete: "new-password", help: "At least 10 characters. A few unrelated words work well." };

export function Login() {
  const { me, ready, signIn } = useSession();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const [unverified, setUnverified] = useState("");
  const toast = useToast();
  // Only an address inside this site may follow a sign-in.
  const wanted = search.get("next") ?? "";
  const next = /^\/(?![/\\])/.test(wanted) ? wanted : null;
  if (!ready) return <Loading />;
  if (me) return <Navigate to={next ?? homeOf(me)} replace />;
  return (
    <AuthFrame title="Sign in" intro="Use your email, or the sign-in ID your school gave you.">
      {unverified && (
        <div className="px-5 pb-4">
          <Notice tone="warn" title="Confirm your email first" action={<Button small onClick={async () => { await api.post("/auth/resend-verification", { email: unverified }); toast("A new link is on its way."); }}>Send the link again</Button>}>We sent a link to {unverified}.</Notice>
        </div>
      )}
      <Form
        fields={[{ name: "identifier", label: "Email or sign-in ID", required: true, autoComplete: "username" }, { name: "password", label: "Password", kind: "password", required: true, autoComplete: "current-password" }]}
        submit="Sign in"
        onSubmit={async (values) => {
          try {
            const fresh = await signIn(values.identifier, values.password);
            navigate(next ?? homeOf(fresh), { replace: true });
          } catch (error: any) {
            if (error.code === "email_unverified") setUnverified(values.identifier);
            else throw error;
          }
        }}
      />
      <div className="flex justify-between px-5 pb-5"><TextLink to="/forgot-password">Forgot password?</TextLink><TextLink to="/register">Register a school</TextLink></div>
    </AuthFrame>
  );
}

export function Register() {
  const { data: boards = [] } = useApi<Row[]>("/public/boards");
  const [sent, setSent] = useState("");
  if (sent) return <AuthFrame title="Check your email" intro={<>We sent a link to <strong>{sent}</strong>. Open it within 48 hours to confirm your address and start setting up your school.</>}><p className="px-5 pb-6 text-soft">Nothing there? Look in spam, or <TextLink to="/login">sign in</TextLink> to have it sent again.</p></AuthFrame>;
  return (
    <AuthFrame wide title="Register your school" intro="Your free trial starts when you confirm your email. No payment details are needed.">
      <Form
        fields={[
          { name: "school_name", label: "School name", required: true, max_length: 160, autoComplete: "organization" },
          { name: "board_code", label: "Board", kind: "choice", required: true, choices: boards.map((b) => [b.code, b.name]), help: "You can review and change every rule later." },
          { name: "city", label: "City or town", required: true, half: true, max_length: 80 }, { name: "state", label: "State", required: true, half: true, max_length: 80 },
          { name: "your_name", label: "Your name", required: true, half: true, autoComplete: "name" }, { name: "phone", label: "Phone", kind: "phone", required: true, autoComplete: "tel" },
          { name: "email", label: "Work email", kind: "email", required: true, autoComplete: "email" }, { ...PASSWORD, label: "Password" },
          { name: "accept_terms", label: "I accept the terms and the privacy notice", kind: "boolean" },
        ]}
        submit="Create the school"
        onSubmit={async (values) => {
          await api.post("/auth/register", values);
          setSent(values.email);
        }}
      >
        <p className="text-xs text-soft">Read the <TextLink to="/terms" target="_blank">terms</TextLink> and the <TextLink to="/privacy" target="_blank">privacy notice</TextLink>.</p>
      </Form>
    </AuthFrame>
  );
}

export function VerifyEmail() {
  const [search] = useSearchParams();
  const [state, setState] = useState<"working" | "done" | string>("working");
  useEffect(() => {
    api.post("/auth/verify-email", { token: search.get("token") ?? "" }).then(() => setState("done"), (error) => setState(error.message));
  }, [search]);
  if (state === "working") return <AuthFrame title="Confirming your email"><Loading rows={2} /></AuthFrame>;
  if (state === "done") return <AuthFrame title="Email confirmed" intro="Your trial has started. Sign in to set up your school."><p className="px-5 pb-6"><TextLink to="/login">Sign in</TextLink></p></AuthFrame>;
  return <AuthFrame title="This link didn't work" intro={state}><p className="px-5 pb-6"><TextLink to="/login">Sign in</TextLink> to have a new link sent.</p></AuthFrame>;
}

export function ForgotPassword() {
  const [sent, setSent] = useState(false);
  if (sent) return <AuthFrame title="Check your email" intro="If that address has an account, a reset link is on its way. It works for one hour."><p className="px-5 pb-6"><TextLink to="/login">Back to sign in</TextLink></p></AuthFrame>;
  return (
    <AuthFrame title="Reset your password" intro="We'll email you a link. If you sign in with an ID instead of an email, ask your school office for a new password.">
      <Form fields={[{ name: "email", label: "Email", kind: "email", required: true, autoComplete: "email" }]} submit="Send the link" onSubmit={async (values) => { await api.post("/auth/forgot-password", values); setSent(true); }} />
    </AuthFrame>
  );
}

export function ResetPassword() {
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  return (
    <AuthFrame title="Choose a new password">
      <Form fields={[PASSWORD]} submit="Save password" onSubmit={async ({ password }) => { await api.post("/auth/reset-password", { token: search.get("token") ?? "", password }); toast("Password changed. Sign in with the new one."); navigate("/login"); }} />
    </AuthFrame>
  );
}

export function AcceptInvite() {
  const [search] = useSearchParams();
  const token = search.get("token") ?? "";
  const { adopt } = useSession();
  const navigate = useNavigate();
  const invite = useApi("/auth/invite", { token });
  if (invite.error) return <AuthFrame title="This invitation has ended" intro={invite.error.message}><p className="px-5 pb-6"><TextLink to="/login">Go to sign in</TextLink></p></AuthFrame>;
  if (!invite.data) return <AuthFrame title="Opening your invitation"><Loading rows={2} /></AuthFrame>;
  return (
    <AuthFrame title={`Join ${invite.data.school}`} intro={`Welcome, ${invite.data.name}. Choose a password for ${invite.data.email}.`}>
      <Form fields={[{ ...PASSWORD, label: "Password" }]} submit="Join" onSubmit={async ({ password }) => { const { access_token } = await api.post("/auth/accept-invite", { token, password }); navigate(homeOf(await adopt(access_token)), { replace: true }); }} />
    </AuthFrame>
  );
}

const CHANGE: FieldSpec[] = [{ name: "current", label: "Current password", kind: "password", required: true, autoComplete: "current-password" }, PASSWORD];

/** The first screen after signing in with a one-time password from the school. */
export function ForcedPassword() {
  const { me, reload } = useSession();
  const navigate = useNavigate();
  if (!me) return <Navigate to="/login" replace />;
  return (
    <AuthFrame title="Choose your own password" intro="The one your school gave you works only once.">
      <Form fields={CHANGE} submit="Save password" onSubmit={async (values) => { await api.post("/auth/change-password", values); await reload(); navigate("/home", { replace: true }); }} />
    </AuthFrame>
  );
}

export function Account() {
  const { me } = useSession();
  const sessions = useApi<Row[]>("/auth/sessions");
  const prefs = useApi(me?.school ? "/notifications/preferences" : null);
  const end = useAction((id: string) => api.delete(`/auth/sessions/${id}`), { done: "Signed out of that device", refresh: ["/auth"] });
  const set = useAction((row: { kind: string; channels: string[] }) => api.put("/notifications/preferences", row), { refresh: ["/notifications/preferences"] });
  const toast = useToast();
  const [round, setRound] = useState(0);
  const device = (agent: string) => (/Edg/.test(agent) ? "Edge" : /Firefox/.test(agent) ? "Firefox" : /Chrome/.test(agent) ? "Chrome" : /Safari/.test(agent) ? "Safari" : "Another app") + (/Android/.test(agent) ? " on Android" : /iPhone|iPad/.test(agent) ? " on iPhone or iPad" : /Windows/.test(agent) ? " on Windows" : /Mac/.test(agent) ? " on a Mac" : "");
  return (
    <Page title="Account and security" intro={me?.user.email ?? undefined} back={{ to: "/home", label: "Home" }}>
      <Sheet title="Change password" className="max-w-xl"><Form key={round} fields={CHANGE} submit="Change password" onSubmit={async (values) => { await api.post("/auth/change-password", values); toast("Password changed. Other devices were signed out."); setRound(round + 1); void sessions.refetch(); }} /></Sheet>
      <Sheet title="Where you're signed in" className="max-w-xl">
        <Load query={sessions}>{(rows) => <ul className="divide-y divide-rule">{rows.map((s) => <li key={s.id} className="flex items-center justify-between gap-3 px-4 py-3"><span><span className="block font-medium">{device(s.device)}</span><span className="text-xs text-soft">Last used {ago(s.last_used_at)}</span></span>{s.current ? <Tag tone="good">This device</Tag> : <Button small onClick={() => end.mutate(s.id)}>Sign out</Button>}</li>)}</ul>}</Load>
      </Sheet>
      {prefs.data && (
        <Sheet title="How we contact you" intro="Everything always appears in the app. Choose what is also sent to you." className="max-w-xl">
          <table className="grid-table"><thead><tr><th>About</th>{prefs.data.available.map((c: string) => <th key={c} className="!text-center">{c === "sms" ? "SMS" : c === "whatsapp" ? "WhatsApp" : c[0].toUpperCase() + c.slice(1)}</th>)}</tr></thead>
            <tbody>{prefs.data.kinds.map((k: Row) => <tr key={k.kind}><td>{k.label}</td>{prefs.data.available.map((c: string) => <td key={c} className="text-center"><input type="checkbox" className="tick align-middle" aria-label={`${k.label} by ${c}`} checked={k.channels.includes(c)} onChange={(event) => set.mutate({ kind: k.kind, channels: event.target.checked ? [...k.channels, c] : k.channels.filter((x: string) => x !== c) })} /></td>)}</tr>)}</tbody></table>
        </Sheet>
      )}
    </Page>
  );
}
