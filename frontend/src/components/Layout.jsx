import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { initials } from "../format.js";
import { useI18n } from "../i18n.jsx";
import LangSwitch from "./LangSwitch.jsx";

// Separation of duties: HR reviewers handle candidates; IE/Admin manages the scoring model.
const MENU = {
  hr_reviewer: [["/", "nav.candidates"], ["/new", "nav.new"], ["/trial", "nav.trial"], ["/audit", "nav.audit"]],
  ie_admin: [["/", "nav.candidates"], ["/ie", "nav.ie"], ["/audit", "nav.audit"]],
};

export function Logo({ size = "sm" }) {
  const box = size === "lg" ? "h-11 w-11 rounded-xl text-base" : "h-9 w-9 rounded-[10px] text-sm";
  return <div className={`flex items-center justify-center bg-brand font-display font-bold text-white ${box}`}>CV</div>;
}

export default function Layout() {
  const { user, logout } = useAuth();
  const { t } = useI18n();
  const items = MENU[user.role] || MENU.hr_reviewer;
  const name = user.full_name || user.username;

  return (
    <div className="flex min-h-screen flex-col bg-canvas">
      <header className="flex flex-wrap items-center gap-x-7 gap-y-3 bg-ink px-8 py-3 text-white">
        <div className="flex items-center gap-2.5">
          <Logo />
          <span className="font-display text-[17px] font-semibold">{t("app.name")}</span>
        </div>
        <nav aria-label={t("nav.main")} className="flex flex-auto flex-wrap gap-1">
          {items.map(([to, key]) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => `rounded-lg px-3.5 py-[11px] text-sm ${
                isActive ? "bg-ink-800 font-semibold text-white" : "font-medium text-line-strong hover:text-white"}`}>
              {t(key)}
            </NavLink>
          ))}
        </nav>
        <div className="flex flex-wrap items-center gap-4">
          <LangSwitch dark />
          <div className="flex items-center gap-2.5">
            <div className={`flex h-9 w-9 items-center justify-center rounded-full text-[13px] font-semibold ${
              user.role === "ie_admin" ? "bg-brand" : "bg-ink-700"}`}>{initials(name)}</div>
            <div className="flex flex-col gap-0.5">
              <span className="text-sm font-semibold">{name}</span>
              <span className="text-xs text-line-strong">{t("role.label", { role: t(`role.${user.role}`) })}</span>
            </div>
          </div>
          <button type="button" onClick={() => logout()}
            className="inline-flex h-10 items-center gap-2 rounded-[10px] border border-ink-600 px-3.5 text-sm font-semibold hover:bg-ink-800">
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
              strokeLinecap="round" strokeLinejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <polyline points="16 17 21 12 16 7" /><line x1="21" y1="12" x2="9" y2="12" /></svg>
            {t("nav.logout")}
          </button>
        </div>
      </header>
      <main className="mx-auto box-border flex w-full max-w-[1360px] flex-1 flex-col gap-6 px-8 pb-12 pt-8">
        <Outlet />
      </main>
    </div>
  );
}

export function PageHeader({ title, subtitle, action }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-2">
        <h1 className="font-display text-[32px] font-semibold tracking-[-0.02em]">{title}</h1>
        {subtitle && <p className="text-sm text-ink-600">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}
