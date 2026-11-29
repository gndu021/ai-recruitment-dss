import { PageHeader } from "../components/Layout.jsx";
import { useI18n } from "../i18n.jsx";

export default function ComingSoon({ titleKey }) {
  const { t } = useI18n();
  return (
    <>
      <PageHeader title={t(titleKey)} />
      <section className="card flex flex-col gap-2 p-6">
        <strong className="text-base">{t("common.soon")}</strong>
        <span className="text-sm text-ink-600">{t("common.soonText")}</span>
      </section>
    </>
  );
}
