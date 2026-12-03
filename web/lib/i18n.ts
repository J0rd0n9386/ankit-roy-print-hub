"use client";

import React, { createContext, useContext, useEffect, useSyncExternalStore } from "react";

export type Lang = "en" | "hi";

const DICT = {
  en: {
    brand: "Ankit Roy Print",
    tagline: "Cloud QR Print SaaS",
    navUpload: "Print / Upload",
    navDashboard: "Shop Dashboard",
    navAdmin: "Owner Admin",
    navSuperAdmin: "Super Admin",
    langToggle: "हिंदी में देखें",
    heroBadge: "Zero-Friction Cybercafe Cloud Printing",
    heroTitle: "Scan QR, Upload PDFs, Pay via UPI & Print Automatically.",
    heroSubtitle:
      "Fast self-service printing for Indian cybercafes and xerox shops. Customers upload from their phone, pay by UPI QR or counter, and the shop's Windows Print Agent prints immediately.",
    shopCodePrompt: "Have a shop QR code?",
    shopCodeLabel: "Enter Shop Code",
    openShopBtn: "Open Shop Upload Page",
    trackPrompt: "Track existing order",
    trackBtn: "Track Order",
    howItWorksTitle: "How Ankit Roy Print works",
    step1Title: "1. Scan Shop QR",
    step1Desc: "Open the shop link — no app install needed for customers.",
    step2Title: "2. Upload & Choose Options",
    step2Desc: "Upload PDFs or images, pick B&W/Color, duplex, paper size & copies with live pricing.",
    step3Title: "3. Pay via UPI / Counter & Print",
    step3Desc: "Instant UPI QR deep-link or counter verification triggers silent automatic printing.",
    uploadCardTitle: "Upload Documents for Print",
    selectFilesLabel: "Choose PDF or Image Files (max 25 MB per file)",
    copiesLabel: "Copies",
    colorLabel: "Print Mode",
    colorBw: "Black & White",
    colorColor: "Color",
    duplexLabel: "Sides (Duplex)",
    duplexNone: "Single-sided (Simplex)",
    duplexLong: "Double-sided (Long edge)",
    duplexShort: "Double-sided (Short edge)",
    paperLabel: "Paper Size",
    orientationLabel: "Orientation",
    orientPortrait: "Portrait",
    orientLandscape: "Landscape",
    customPagesLabel: "Custom Page Range (optional)",
    calculateQuoteBtn: "Calculate Live Price",
    customerNameLabel: "Your Name (optional)",
    customerPhoneLabel: "Mobile Number (optional)",
    paymentMethodTitle: "Choose Payment Method",
    payUpi: "UPI QR / App",
    payCounter: "Pay at Counter",
    payRazorpay: "Razorpay Online",
    placeOrderBtn: "Place Print Order",
    upiInstructions: "Scan the UPI QR or tap the payment app button below, then enter your 12-digit UTR/reference number.",
    openUpiApp: "Pay with UPI App",
    utrLabel: "UPI UTR / Reference Number",
    submitUtrBtn: "Submit UTR & Notify Shop",
    orderStatusTitle: "Live Order Status",
    refreshStatusBtn: "Refresh Status",
    dashTitle: "Shopkeeper & Staff Dashboard",
    dashLoginTitle: "Shop Login",
    mobileLabel: "Mobile Number",
    emailOrMobileLabel: "Email or Mobile Number",
    passwordLabel: "Password",
    loginBtn: "Sign In",
    logoutBtn: "Sign Out",
    todayOrders: "Today's Orders",
    todayPages: "Today's Pages (B&W / Color)",
    todayEarnings: "Today's Revenue",
    pendingQueue: "Live Queue",
    printerStatusTitle: "Printer & Agent Status",
    planExpiryTitle: "Subscription Plan Expiry",
    tabQueue: "Live Print Queue",
    tabSettings: "Rates & UPI Settings",
    tabReports: "Order History & Export",
    tabPoster: "QR Poster",
    tabStaff: "Staff Accounts",
    adminTitle: "Platform Owner Admin Panel",
    adminLoginTitle: "Platform Owner Sign In",
    superAdminTitle: "Super Admin Portal",
    superAdminLoginTitle: "Super Admin Sign In",
    createShopTitle: "Add New Cybercafe (Invite-Only)",
    setupTitle: "Activate Your Shop Account",
    setupSubtitle: "Set your shopkeeper login password to access the dashboard and Windows Print Agent.",
    regTitle: "Cybercafe Registration & Membership",
    regSubtitle: "Cyberzone Daily Use is active free. New shops register here and activate access for ₹50/month or with a Super Admin free code.",
    regTabNew: "1. Register Shop",
    regTabPay: "2. Pay ₹50 / Renew",
    regTabCode: "3. Super Admin Code",
    regPlanBadge: "₹50 / Month • Full SaaS Access",
  },
  hi: {
    brand: "Ankit Roy Print",
    tagline: "क्लाउड QR प्रिंट प्लेटफ़ॉर्म",
    navUpload: "प्रिंट / अपलोड",
    navDashboard: "दुकान डैशबोर्ड",
    navAdmin: "ओनर एडमिन",
    navSuperAdmin: "सुपर एडमिन",
    langToggle: "Switch to English",
    heroBadge: "साइबरकैफे के लिए स्मार्ट क्लाउड प्रिंटिंग",
    heroTitle: "QR स्कैन करें, PDF अपलोड करें, UPI से भुगतान करें और तुरंत प्रिंट पाएं।",
    heroSubtitle:
      "भारतीय साइबरकैफे और ज़ेरॉक्स दुकानों के लिए तेज़ सेल्फ-सर्विस प्रिंटिंग। ग्राहक फ़ोन से फ़ाइल अपलोड करते हैं, UPI QR या काउंटर से भुगतान करते हैं, और दुकान का एजेंट अपने आप प्रिंट करता है।",
    shopCodePrompt: "दुकान का कोड डालें",
    shopCodeLabel: "शॉप कोड",
    openShopBtn: "दुकान पेज खोलें",
    trackPrompt: "ऑर्डर स्टेटस देखें",
    trackBtn: "ट्रैक करें",
    howItWorksTitle: "यह कैसे काम करता है",
    step1Title: "1. दुकान का QR स्कैन करें",
    step1Desc: "किसी ऐप की ज़रूरत नहीं — सीधे मोबाइल ब्राउज़र में खुलता है।",
    step2Title: "2. फ़ाइल व विकल्प चुनें",
    step2Desc: "PDF या फोटो अपलोड करें, B&W/Color, डबल-साइड व पेपर साइज चुनें और लाइव कीमत देखें।",
    step3Title: "3. UPI / काउंटर भुगतान व प्रिंट",
    step3Desc: "UPI QR या काउंटर पेमेंट वेरिफाई होते ही दुकान के प्रिंटर पर प्रिंट निकलता है।",
    uploadCardTitle: "प्रिंट के लिए दस्तावेज़ अपलोड करें",
    selectFilesLabel: "PDF या इमेज फ़ाइलें चुनें (अधिकतम 25 MB प्रति फ़ाइल)",
    copiesLabel: "कॉपी संख्या",
    colorLabel: "प्रिंट प्रकार",
    colorBw: "ब्लैक एंड व्हाइट",
    colorColor: "रंगीन (Color)",
    duplexLabel: "दोनों तरफ़ (Duplex)",
    duplexNone: "एक तरफ़ (Single-sided)",
    duplexLong: "दोनों तरफ़ (Long edge)",
    duplexShort: "दोनों तरफ़ (Short edge)",
    paperLabel: "पेपर साइज",
    orientationLabel: "ओरिएंटेशन",
    orientPortrait: "पोर्ट्रेट (सीधा)",
    orientLandscape: "लैंडस्केप (आड़ा)",
    customPagesLabel: "कस्टम पेज रेंज (वैकल्पिक)",
    calculateQuoteBtn: "लाइव कीमत देखें",
    customerNameLabel: "आपका नाम (वैकल्पिक)",
    customerPhoneLabel: "मोबाइल नंबर (वैकल्पिक)",
    paymentMethodTitle: "भुगतान का तरीका चुनें",
    payUpi: "UPI QR / ऐप",
    payCounter: "काउंटर पर नकद/UPI",
    payRazorpay: "रेज़रपे ऑनलाइन",
    placeOrderBtn: "प्रिंट ऑर्डर कन्फ़र्म करें",
    upiInstructions: "नीचे दिया गया UPI QR स्कैन करें या UPI ऐप बटन दबाएं, फिर 12 अंकों का UTR नंबर दर्ज करें।",
    openUpiApp: "UPI ऐप से भुगतान करें",
    utrLabel: "UPI UTR / रेफरेंस नंबर",
    submitUtrBtn: "UTR सबमिट करें",
    orderStatusTitle: "लाइव ऑर्डर स्टेटस",
    refreshStatusBtn: "स्टेटस रिफ़्रेश करें",
    dashTitle: "दुकानदार और स्टाफ डैशबोर्ड",
    dashLoginTitle: "शॉप लॉगिन",
    mobileLabel: "मोबाइल नंबर",
    emailOrMobileLabel: "ईमेल या मोबाइल नंबर",
    passwordLabel: "पासवर्ड",
    loginBtn: "लॉगिन करें",
    logoutBtn: "लॉगआउट",
    todayOrders: "आज के ऑर्डर",
    todayPages: "आज के पेज (B&W / Color)",
    todayEarnings: "आज की कमाई",
    pendingQueue: "लाइव कतार",
    printerStatusTitle: "प्रिंटर और एजेंट स्थिति",
    planExpiryTitle: "प्लान वैधता (Expiry)",
    tabQueue: "लाइव प्रिंट कतार",
    tabSettings: "रेट और UPI सेटिंग्स",
    tabReports: "ऑर्डर हिस्ट्री व एक्सपोर्ट",
    tabPoster: "QR पोस्टर",
    tabStaff: "स्टाफ प्रबंधन",
    adminTitle: "प्लेटफ़ॉर्म ओनर एडमिन पैनल",
    adminLoginTitle: "एडमिन लॉगिन",
    superAdminTitle: "सुपर एडमिन पोर्टल",
    superAdminLoginTitle: "सुपर एडमिन लॉगिन",
    createShopTitle: "नई दुकान जोड़ें (इनवाइट-ओनली)",
    setupTitle: "अपना शॉप अकाउंट सक्रिय करें",
    setupSubtitle: "डैशबोर्ड और विंडोज़ प्रिंट एजेंट के लिए अपना पासवर्ड सेट करें।",
    regTitle: "नई दुकान रजिस्ट्रेशन व मेंबरशिप",
    regSubtitle: "Cyberzone निःशुल्क है। अन्य साइबरकैफे यहां रजिस्टर करें और ₹50/माह भुगतान या सुपर एडमिन कोड से सेवा चालू करें।",
    regTabNew: "1. दुकान रजिस्टर करें",
    regTabPay: "2. ₹50 भुगतान / रिन्यू",
    regTabCode: "3. सुपर एडमिन कोड",
    regPlanBadge: "₹50 / माह • पूरा क्लाउड प्रिंट पैक",
  },
} as const;

export type DictKey = keyof typeof DICT.en;

interface I18nContextValue {
  lang: Lang;
  toggleLang: () => void;
  t: (key: DictKey) => string;
}

const I18nContext = createContext<I18nContextValue>({
  lang: "en",
  toggleLang: () => {},
  t: (key) => DICT.en[key],
});

const LANG_EVENT = "arp-lang-change";

function subscribeLang(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => cb();
  window.addEventListener(LANG_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(LANG_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

function getLangSnapshot(): Lang {
  if (typeof window === "undefined") return "en";
  return window.localStorage.getItem("arp_lang") === "hi" ? "hi" : "en";
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const lang = useSyncExternalStore<Lang>(
    subscribeLang,
    getLangSnapshot,
    () => "en"
  );

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  function toggleLang() {
    const next: Lang = lang === "en" ? "hi" : "en";
    window.localStorage.setItem("arp_lang", next);
    window.dispatchEvent(new Event(LANG_EVENT));
  }

  return React.createElement(
    I18nContext.Provider,
    {
      value: {
        lang,
        toggleLang,
        t: (key: DictKey) => DICT[lang][key] ?? DICT.en[key],
      },
    },
    children
  );
}

export function useI18n() {
  return useContext(I18nContext);
}
