import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Logo } from "../components/Layout.jsx";
import LangSwitch from "../components/LangSwitch.jsx";
import { useI18n } from "../i18n.jsx";

export default function Login() {
  const { user, ready, expired, login } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  if (ready && user) return <Navigate to={location.state?.from || "/"} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      navigate(location.state?.from || "/", { replace: true });
    } catch (err) {
      setError(err.status === 401 ? t("login.failed") : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-wrap bg-canvas">
      <section className="box-border flex min-h-[360px] flex-[1_1_420px] flex-col justify-between gap-12 bg-ink p-12 text-white">
        <div className="flex items-center gap-3">
          <Logo size="lg" />
          <span className="font-display text-xl font-semibold">{t("app.name")}</span>
        </div>
        <div className="flex max-w-[460px] flex-col gap-4">
          <h2 className="font-display text-[40px] font-semibold leading-[1.1] tracking-[-0.02em]">{t("login.heroTitle")}</h2>
          <p className="text-base leading-relaxed text-line-strong">{t("login.heroText")}</p>
        </div>
        <span className="text-[13px] text-line-strong">{t("login.kvkk")}</span>
      </section>

      <main className="box-border flex flex-[1_1_520px] flex-col gap-6 px-12 pb-12 pt-8">
        <div className="flex justify-end"><LangSwitch /></div>
        <div className="flex flex-1 items-center justify-center">
          <form onSubmit={submit} className="flex w-full max-w-[420px] flex-col gap-5" noValidate>
            <div className="flex flex-col gap-2">
              <h1 className="font-display text-[30px] font-semibold tracking-[-0.02em]">{t("login.title")}</h1>
              <p className="text-[15px] text-ink-600">{t("login.subtitle")}</p>
            </div>
            {(error || expired) && (
              <p role="alert" className="rounded-[10px] border border-warn-line bg-warn-soft px-3.5 py-3 text-sm font-semibold text-warn">
                {error || t("login.expired")}
              </p>
            )}
            <div className="flex flex-col gap-1.5">
              <label htmlFor="username" className="text-sm font-semibold">{t("login.username")}</label>
              <input id="username" autoComplete="username" value={username} required
                onChange={(e) => setUsername(e.target.value)} className="field h-12 text-[15px]" />
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="password" className="text-sm font-semibold">{t("login.password")}</label>
              <div className="relative flex">
                <input id="password" type={show ? "text" : "password"} autoComplete="current-password" value={password}
                  required onChange={(e) => setPassword(e.target.value)} className="field h-12 flex-1 pr-14 text-[15px]" />
                <button type="button" onClick={() => setShow(!show)} aria-label={show ? t("login.hide") : t("login.show")}
                  className="absolute right-0.5 top-0.5 flex h-11 w-11 items-center justify-center text-ink-600">
                  <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
                    strokeLinecap="round" strokeLinejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                    <circle cx="12" cy="12" r="3" /></svg>
                </button>
              </div>
            </div>
            <button type="submit" disabled={busy || !username || !password} className="btn-primary h-12 text-[15px]">
              {busy ? t("login.submitting") : t("login.submit")}
            </button>
            <div className="flex items-start gap-3 rounded-xl border border-line bg-white p-4">
              <div className="flex h-8 w-8 flex-none items-center justify-center rounded-lg bg-brand-50 text-brand">
                <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
                  strokeLinecap="round" strokeLinejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
              </div>
              <div className="flex flex-col gap-1">
                <strong className="text-sm">{t("app.advisory")}</strong>
                <span className="text-[13px] leading-normal text-ink-600">{t("login.noteText")}</span>
              </div>
            </div>
            <p className="text-xs text-ink-600">{t("login.noAccount")}</p>
          </form>
        </div>
      </main>
    </div>
  );
}
