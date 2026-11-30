/** Display name of the CV extractor stored on a profile ("rule_based_v2", "llm_v1:<model>"). */
export const readerName = (extractor, t) =>
  !extractor ? "—" : extractor.startsWith("llm") ? t("new.reader.llm") : t("new.reader.rule_based");
