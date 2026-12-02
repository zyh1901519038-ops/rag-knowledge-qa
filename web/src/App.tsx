import { useCallback, useEffect, useState } from "react";
import {
  clearByokConfig,
  getDemoStatus,
  getHealth,
  listDocuments,
  loadByokConfig,
  saveByokConfig,
  type ByokConfig,
} from "./api/client";
import type { DemoStatusResponse, DocumentRecord, HealthResponse } from "./types/api";
import { ByokModal } from "./components/ByokModal";
import { DemoBanner } from "./components/DemoBanner";
import { Navbar, type ActiveTab } from "./components/Navbar";
import { ChatWorkbench } from "./pages/ChatWorkbench";
import { KnowledgeBase } from "./pages/KnowledgeBase";
import { EvalDashboard } from "./pages/EvalDashboard";

const THEME_STORAGE_KEY = "b2_hybrid_rag_theme";

function getInitialTheme(): "dark" | "light" {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // Ignore storage errors
  }
  return "dark";
}

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("chat");
  const [theme, setTheme] = useState<"dark" | "light">(getInitialTheme);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [demoStatus, setDemoStatus] = useState<DemoStatusResponse | null>(null);
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [byok, setByok] = useState<ByokConfig>(() => loadByokConfig());
  const [byokModalOpen, setByokModalOpen] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore
    }
  }, [theme]);

  const refreshGlobalState = useCallback(async () => {
    const [hRes, dRes, docsRes] = await Promise.allSettled([
      getHealth(),
      getDemoStatus(),
      listDocuments(),
    ]);
    if (hRes.status === "fulfilled") setHealth(hRes.value);
    if (dRes.status === "fulfilled") setDemoStatus(dRes.value);
    if (docsRes.status === "fulfilled") setDocs(docsRes.value);
  }, []);

  useEffect(() => {
    refreshGlobalState();
  }, [refreshGlobalState]);

  const hasByok = Boolean(byok.apiKey.trim());

  const handleSaveByok = (cfg: ByokConfig) => {
    saveByokConfig(cfg);
    setByok(cfg);
  };

  const handleClearByok = () => {
    clearByokConfig();
    setByok({ apiKey: "", baseUrl: "", model: "" });
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <Navbar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        health={health}
        demoStatus={demoStatus}
        hasByok={hasByok}
        onOpenByok={() => setByokModalOpen(true)}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === "dark" ? "light" : "dark"))}
      />

      <DemoBanner
        status={demoStatus}
        hasByok={hasByok}
        onOpenByok={() => setByokModalOpen(true)}
      />

      <div className="min-h-[calc(100vh-56px)]">
        {activeTab === "chat" && (
          <ChatWorkbench
            docs={docs}
            byok={byok}
            onAfterChat={() => {
              getDemoStatus()
                .then(setDemoStatus)
                .catch(() => {});
            }}
          />
        )}
        {activeTab === "kb" && (
          <KnowledgeBase
            docs={docs}
            demoStatus={demoStatus}
            onRefresh={refreshGlobalState}
          />
        )}
        {activeTab === "eval" && <EvalDashboard />}
      </div>

      <ByokModal
        open={byokModalOpen}
        config={byok}
        onSave={handleSaveByok}
        onClear={handleClearByok}
        onClose={() => setByokModalOpen(false)}
      />
    </div>
  );
}
