import { useCallback, useState } from "react";
import { ChatWorkspace } from "../features/chat/ui/ChatWorkspace";
import { FeedbackJournal } from "../features/feedback/ui/FeedbackJournal";
import { DemoLogin } from "../features/session/ui/DemoLogin";
import { EditionConflictReport } from "../features/sources/ui/EditionConflictReport";
import type { Profile } from "../entities/session";
import { ServiceHealth } from "./ServiceHealth";

const PROFILE_NAMES: Record<Profile, string> = { employee: "Сотрудник", specialist: "Специалист" };

export function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [expired, setExpired] = useState(false);
  const [activity, setActivity] = useState(0);
  const onActivity = useCallback(() => setActivity((previous) => previous + 1), []);
  const onSessionExpired = useCallback(() => {
    setProfile(null);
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
            <button type="button" className="secondary" onClick={() => setProfile(null)}>
              Сменить профиль
            </button>
          </div>}
        </div>
      </header>
      <main className="shell">
        <header className="page-heading">
          <h1>Вопросы по документам</h1>
          <p className="muted">Узнайте, кто подписывает агентский договор на нужную дату.</p>
        </header>
        {expired && <p className="problem" role="alert">Сессия истекла. Войдите снова.</p>}
        {profile ? (
          <>
            <EditionConflictReport onSessionExpired={onSessionExpired} />
            <FeedbackJournal revision={activity} onSessionExpired={onSessionExpired} />
            <ChatWorkspace onSessionExpired={onSessionExpired} onActivity={onActivity} />
          </>
        ) : (
          <DemoLogin onSignIn={(nextProfile) => {
            setExpired(false);
            setProfile(nextProfile);
          }} />
        )}
        <ServiceHealth />
      </main>
    </>
  );
}
