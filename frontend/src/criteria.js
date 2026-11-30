// Turkish labels for the rubric criteria and bands. Criteria, weights and band ranges always come
// from the active scoring model (/rubrics/*.json via the API); English text comes from the rubric
// itself. A criterion missing here falls back to the rubric's English text.
const TR = {
  technical_skills: {
    name: "Teknik beceriler ve diller",
    bands: ["Beceriler yalnızca listelenmiş, kullanım kanıtı yok.",
      "Bazı beceriler projelerde kullanılmış, çoğu kanıtsız.",
      "Becerilerin çoğu somut proje veya iş kullanımıyla destekleniyor.",
      "Her temel beceri ayrıntılı ve tutarlı kullanım kanıtıyla destekleniyor."],
  },
  projects: {
    name: "Projeler ve portfolyo",
    bands: ["Doğrulanabilir proje yok ya da yalnızca başlık var.",
      "Proje var ama rol, araçlar veya çıktı eksik (ör. \"geliştirdik\").",
      "Bireysel rolü, araçları ve çıktısı belirtilmiş, basit olmayan projeler.",
      "Ölçülebilir, açıklanmış çıktıları ve testleri olan birden fazla ayrıntılı proje."],
  },
  experience: {
    name: "Staj, iş ve uygulamalı deneyim",
    bands: ["İlgili deneyim yok ya da yalnızca teknik olmayan görevler.",
      "Kısa veya belirsiz anlatılmış teknik deneyim.",
      "Sorumluluk içeren somut teknik görevler.",
      "Net sorumluluk ve sonuçları olan sürekli teknik çalışma."],
  },
  education: {
    name: "Eğitim ve teknik altyapı",
    bands: ["İlgili bölüm veya ders belirtilmemiş.",
      "İlgili bölüm, teknik içerik hakkında az ayrıntı.",
      "Somut teknik dersler veya uygulamalı çalışmalarla ilgili bölüm.",
      "Uygulamalı projelerle güçlü, ayrıntılı teknik altyapı."],
  },
  certificates: {
    name: "Sertifikalar ve öğrenim",
    bands: ["Yok ya da pozisyonla ilgisiz.",
      "Uygulaması olmayan, yalnızca katılım belgeleri.",
      "Uygulamalı proje veya alıştırması olan ilgili eğitim.",
      "İşte veya projelerde açıkça uygulanmış, ilgili ve uygulamalı öğrenim."],
  },
  evidence_clarity: {
    name: "Kanıtların açıklığı",
    bands: ["İddialar hiçbir proje veya görevle eşleşmiyor.",
      "Bazı iddialar eşleşiyor; tarih, rol veya teknolojiler tutarsız ya da eksik.",
      "İddialar büyük ölçüde tutarlı ve izlenebilir.",
      "Tüm iddialar tutarlı ve belirli çalışmalara izlenebilir."],
  },
  technical_accuracy: { name: "Teknik doğruluk" },
  problem_solving: { name: "Problem çözme yaklaşımı" },
  software_fundamentals: { name: "Yazılım mühendisliği temelleri" },
  explanation_clarity: { name: "Teknik anlatım netliği" },
};

const TR_INTERVIEW_BANDS = [
  "Cevap yok ya da temel teknik hatalar baskın.",
  "Bazı doğru kavramlar var; gerekçe veya uygulama adımları eksik.",
  "Ana problem doğru çözülmüş; bazı ayrıntılar sınırlı.",
  "Teknik olarak güçlü ve gerekçeli; uç durumları ve alternatifleri düşünüyor.",
];
const TR_BAND_LABELS = {
  cv: ["Zayıf / yüzeysel", "Kısmen yeterli", "Somut ve yeterli", "Güçlü, ayrıntılı kanıt"],
  interview: ["Yetersiz", "Gelişmekte", "İyi", "Güçlü"],
};
const TR_COMPONENTS = { cv: "CV", interview: "Teknik mülakat", coding_exercise: "Kodlama ödevi" };

export function criterionName(criterion, lang) {
  return lang === "tr" ? TR[criterion.id]?.name ?? criterion.name : criterion.name;
}

export function componentName(component, lang) {
  return lang === "tr" ? TR_COMPONENTS[component.id] ?? component.name : component.name;
}

/** Band of a 0-100 score for a criterion: { index, range, label, description } or null. */
export function bandFor(criterion, componentId, score, lang) {
  if (score == null || Number.isNaN(score)) return null;
  const index = criterion.scoring_rules.findIndex((r) => score >= r.range[0] && score <= r.range[1]);
  if (index < 0) return null;
  const rule = criterion.scoring_rules[index];
  if (lang !== "tr") return { index, range: rule.range, label: rule.label, description: rule.description };
  const descriptions = TR[criterion.id]?.bands ?? (componentId === "interview" ? TR_INTERVIEW_BANDS : null);
  return {
    index, range: rule.range,
    label: TR_BAND_LABELS[componentId]?.[index] ?? rule.label,
    description: descriptions?.[index] ?? rule.description,
  };
}

// CV criterion -> extracted section that holds its evidence (for "show evidence" links).
export const CV_EVIDENCE_SECTION = {
  technical_skills: "skills", projects: "projects", experience: "experience", education: "education",
  certificates: "certificates", evidence_clarity: "warnings",
};
