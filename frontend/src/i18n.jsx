import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { storage } from "./storage.js";

// UI strings in Turkish and English. Keys are grouped by screen; `{name}` placeholders are filled by t().
const DICT = {
  tr: {
    "app.name": "[Uygulama adı]",
    "app.advisory": "Bu sistem karar desteğidir, son karar insanındır.",
    "nav.main": "Ana menü",
    "nav.candidates": "Adaylar",
    "nav.new": "Yeni aday",
    "nav.ie": "IE paneli",
    "nav.audit": "Denetim kaydı",
    "nav.logout": "Çıkış",
    "nav.language": "Dil seçimi",
    "role.hr_reviewer": "İK Değerlendiricisi",
    "role.ie_admin": "IE / Yönetici",
    "role.label": "Rol: {role}",
    "common.loading": "Yükleniyor…",
    "common.error": "Veriler yüklenemedi: {msg}",
    "common.back": "← Adaylar",
    "common.none": "Yok",
    "common.soon": "Bu ekran hazırlanıyor.",
    "common.soonText": "Bu bölümün yeni tasarımı sonraki adımda eklenecek.",

    "login.heroTitle": "CV ve mülakatları kanıta dayalı değerlendirin.",
    "login.heroText": "Her puan, CV metnindeki ya da mülakat kaydındaki kaynağına bağlanır. Düzeltmeler gerekçesiyle kayda geçer.",
    "login.kvkk": "Aday verileri açık rıza ile ve KVKK kapsamında işlenir.",
    "login.title": "Giriş yap",
    "login.subtitle": "Kurum hesabınızla devam edin.",
    "login.username": "Kullanıcı adı",
    "login.password": "Şifre",
    "login.show": "Şifreyi göster",
    "login.hide": "Şifreyi gizle",
    "login.submit": "Giriş yap",
    "login.submitting": "Giriş yapılıyor…",
    "login.failed": "Kullanıcı adı veya şifre hatalı.",
    "login.expired": "Oturumunuzun süresi doldu; lütfen yeniden giriş yapın.",
    "login.noteText": "Puanlar ve uyarılar değerlendirmenize yardımcı olur; aday hakkındaki kararı yetkili kişi verir.",
    "login.noAccount": "Hesaplar yönetici tarafından açılır; kayıt ve şifre sıfırlama ekranı yoktur.",

    "list.title": "Adaylar",
    "list.subtitle": "Adaylar kimlik bilgisi olmadan, kodla listelenir. Puanlar karar desteği içindir.",
    "list.heading": "Aday listesi",
    "list.count": "{n} aday",
    "list.search": "Aday kodu",
    "list.sort": "Sırala",
    "list.sort.updated": "Son güncelleme",
    "list.sort.final": "Nihai puan",
    "list.sort.code": "Aday kodu",
    "list.filter": "Durum filtresi",
    "list.all": "Tümü",
    "list.col.code": "Aday kodu",
    "list.col.status": "Durum",
    "list.col.cv": "CV puanı",
    "list.col.interview": "Mülakat puanı",
    "list.col.final": "Nihai puan",
    "list.col.warnings": "Uyarılar",
    "list.col.updated": "Son güncelleme",
    "list.open": "Detayı aç",
    "list.notScored": "Puanlanmadı",
    "list.notComputed": "Hesaplanmadı",
    "list.noInterview": "Mülakat yok",
    "list.cvOnly": "Yalnızca CV ön değerlendirmesi",
    "list.incomplete": "Doğrulanmamış kriter var",
    "list.warnings": "{n} uyarı",
    "list.checks": "{n} kontrol",
    "list.empty": "Bu filtrelerle eşleşen aday yok.",
    "list.formula": "Nihai puan = {cv} × CV puanı + {iv} × mülakat puanı · puanlama modeli {version}",

    "status.uploaded": "Yüklendi",
    "status.parsed": "CV okundu",
    "status.scored": "Puanlandı",
    "status.reviewed": "İncelendi",

    "detail.loading": "Aday yükleniyor…",
  },
  en: {
    "app.name": "[App name]",
    "app.advisory": "This system supports decisions; the final decision is made by a person.",
    "nav.main": "Main menu",
    "nav.candidates": "Candidates",
    "nav.new": "New candidate",
    "nav.ie": "IE panel",
    "nav.audit": "Audit log",
    "nav.logout": "Sign out",
    "nav.language": "Language",
    "role.hr_reviewer": "HR Reviewer",
    "role.ie_admin": "IE / Admin",
    "role.label": "Role: {role}",
    "common.loading": "Loading…",
    "common.error": "Could not load data: {msg}",
    "common.back": "← Candidates",
    "common.none": "None",
    "common.soon": "This screen is being prepared.",
    "common.soonText": "The new design of this section is added in the next step.",

    "login.heroTitle": "Evaluate CVs and interviews with evidence.",
    "login.heroText": "Every score links to its source in the CV text or the interview recording. Corrections are logged with a reason.",
    "login.kvkk": "Candidate data is processed with explicit consent under KVKK.",
    "login.title": "Sign in",
    "login.subtitle": "Continue with your organisation account.",
    "login.username": "Username",
    "login.password": "Password",
    "login.show": "Show password",
    "login.hide": "Hide password",
    "login.submit": "Sign in",
    "login.submitting": "Signing in…",
    "login.failed": "Incorrect username or password.",
    "login.expired": "Your session has expired; please sign in again.",
    "login.noteText": "Scores and warnings support your assessment; an authorised person makes the decision about a candidate.",
    "login.noAccount": "Accounts are created by an administrator; there is no sign-up or password reset screen.",

    "list.title": "Candidates",
    "list.subtitle": "Candidates are listed by code, without identity data. Scores support decisions only.",
    "list.heading": "Candidate list",
    "list.count": "{n} candidates",
    "list.count.one": "1 candidate",
    "list.search": "Candidate code",
    "list.sort": "Sort",
    "list.sort.updated": "Last updated",
    "list.sort.final": "Final score",
    "list.sort.code": "Candidate code",
    "list.filter": "Status filter",
    "list.all": "All",
    "list.col.code": "Candidate code",
    "list.col.status": "Status",
    "list.col.cv": "CV score",
    "list.col.interview": "Interview score",
    "list.col.final": "Final score",
    "list.col.warnings": "Warnings",
    "list.col.updated": "Last updated",
    "list.open": "Open details",
    "list.notScored": "Not scored",
    "list.notComputed": "Not computed",
    "list.noInterview": "No interview",
    "list.cvOnly": "CV-only pre-evaluation",
    "list.incomplete": "Unverified criterion",
    "list.warnings": "{n} warnings",
    "list.warnings.one": "1 warning",
    "list.checks": "{n} to check",
    "list.empty": "No candidates match these filters.",
    "list.formula": "Final score = {cv} × CV score + {iv} × interview score · scoring model {version}",

    "status.uploaded": "Uploaded",
    "status.parsed": "CV parsed",
    "status.scored": "Scored",
    "status.reviewed": "Reviewed",

    "detail.loading": "Loading candidate…",
  },
};

const LangContext = createContext(null);

export function LangProvider({ children }) {
  const [lang, setLangState] = useState(() => (storage.get("lang") === "en" ? "en" : "tr"));
  const setLang = useCallback((value) => {
    setLangState(value);
    storage.set("lang", value);
    document.documentElement.lang = value;
  }, []);
  const t = useCallback((key, vars = {}) => {
    // Singular form "<key>.one" is used when vars.n === 1 and the language defines it.
    const singular = vars.n === 1 ? DICT[lang][`${key}.one`] : undefined;
    const text = singular ?? DICT[lang][key] ?? DICT.tr[key] ?? key;
    return text.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? `{${k}}`));
  }, [lang]);
  const value = useMemo(() => ({ lang, setLang, t, locale: lang === "tr" ? "tr-TR" : "en-GB" }), [lang, setLang, t]);
  return <LangContext.Provider value={value}>{children}</LangContext.Provider>;
}

export const useI18n = () => useContext(LangContext);
