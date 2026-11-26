import { useCallback, useState } from "react";
import { ChatWorkspace } from "../features/chat/ui/ChatWorkspace";
import { FeedbackJournal } from "../features/feedback/ui/FeedbackJournal";
import { DemoLogin } from "../features/session/ui/DemoLogin";
import { EditionConflictReport } from "../features/sources/ui/EditionConflictReport";
import { MetadataReviewWorkspace } from "../features/metadata/ui/MetadataReviewWorkspace";
import type { Profile } from "../entities/session";
import { ServiceHealth } from "./ServiceHealth";

const PROFILE_NAMES: Record<Profile, string> = { employee: "Сотрудник", specialist: "Специалист" };

export function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [view, setView] = useState<"chat" | "metadata">("chat");
  const [expired, setExpired] = useState(false);
  const [activity, setActivity] = useState(0);
  const onActivity = useCallback(() => setActivity((previous) => previous + 1), []);
  const onSessionExpired = useCallback(() => {
    setProfile(null);
    setView("chat");
    setExpired(true);
  }, []);

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true">К</span>
            <span>ИИ Кузница</span>
          </div>
          {profile && <div className="account">
            <span className="profile">{PROFILE_NAMES[profile]}</span>
            <button type="button" className="secondary" onClick={() => { setProfile(null); setView("chat"); }}>
              Сменить профиль
            </button>
          </div>}
        </div>
      </header>
      <main className="shell">
        <header className="page-heading">
          <h1>{profile === "specialist" && view === "metadata" ? "Проверка метаданных" : "Вопросы по документам"}</h1>
          <p className="muted">{profile === "specialist" && view === "metadata"
            ? "Проверяйте предложения по документам и применяйте подтверждённые данные к редакциям."
            : "Узнайте, кто подписывает агентский договор на нужную дату."}</p>
        </header>
        {expired && <p className="problem" role="alert">Сессия истекла. Войдите снова.</p>}
        {profile ? (
          <>
            {profile === "specialist" && <nav className="app-tabs" aria-label="Разделы приложения">
              <button type="button" className={view === "chat" ? "primary" : "secondary"}
                aria-pressed={view === "chat"} onClick={() => setView("chat")}>Вопросы</button>
              <button type="button" className={view === "metadata" ? "primary" : "secondary"}
                aria-pressed={view === "metadata"} onClick={() => setView("metadata")}>Проверка метаданных</button>
            </nav>}
            {profile === "specialist" && view === "metadata" ? (
              <MetadataReviewWorkspace onSessionExpired={onSessionExpired} />
            ) : <>
              <EditionConflictReport onSessionExpired={onSessionExpired} />
              <FeedbackJournal revision={activity} onSessionExpired={onSessionExpired} />
              <ChatWorkspace onSessionExpired={onSessionExpired} onActivity={onActivity} />
            </>}
          </>
        ) : (
          <DemoLogin onSignIn={(nextProfile) => {
            setExpired(false);
            setView("chat");
            setProfile(nextProfile);
          }} />
        )}
        <ServiceHealth />
      </main>
    </>
  );
}
