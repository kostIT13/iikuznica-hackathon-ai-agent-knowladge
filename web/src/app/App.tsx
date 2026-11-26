import { useCallback, useState } from "react";
import { ChatWorkspace } from "../features/chat/ui/ChatWorkspace";
import { FeedbackJournal } from "../features/feedback/ui/FeedbackJournal";
import { DemoLogin } from "../features/session/ui/DemoLogin";
import { endSession } from "../features/session/api/session";
import { EditionConflictReport } from "../features/sources/ui/EditionConflictReport";
import { MetadataReviewWorkspace } from "../features/metadata/ui/MetadataReviewWorkspace";
import { ProcessStageReviewWorkspace } from "../features/processes/ui/ProcessStageReviewWorkspace";
import { ProcessWizardWorkspace } from "../features/processes/ui/ProcessWizardWorkspace";
import { ContractReviewWorkspace } from "../features/contract-review/ui/ContractReviewWorkspace";
import { DuplicateReviewWorkspace } from "../features/documents/ui/DuplicateReviewWorkspace";
import { QualityQueue } from "../features/quality/ui/QualityQueue";
import type { Profile } from "../entities/session";
import { ServiceHealth } from "./ServiceHealth";

const PROFILE_NAMES: Record<Profile, string> = { employee: "Сотрудник", specialist: "Специалист" };

export function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [view, setView] = useState<"chat" | "wizard" | "contract" | "metadata" | "processes" | "duplicates" | "quality">("chat");
  const [expired, setExpired] = useState(false);
  const [activity, setActivity] = useState(0);
  const [logoutError, setLogoutError] = useState("");
  const onActivity = useCallback(() => setActivity((previous) => previous + 1), []);
  const onSessionExpired = useCallback(() => {
    setProfile(null);
    setView("chat");
    setExpired(true);
  }, []);
  const signOut = useCallback(async () => {
    try {
      await endSession();
      setProfile(null);
      setView("chat");
      setLogoutError("");
    } catch {
      setLogoutError("Не удалось завершить сессию. Повторите попытку.");
    }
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
            <button type="button" className="secondary" onClick={() => void signOut()}>
              Выйти
            </button>
          </div>}
        </div>
      </header>
      <main className="shell">
        <header className="page-heading">
          <h1>{view === "wizard" ? "Мастер процесса"
            : view === "contract" ? "Проверка договора"
            : profile === "specialist" && view === "metadata" ? "Проверка метаданных"
            : profile === "specialist" && view === "processes" ? "Проверка этапов процессов"
            : profile === "specialist" && view === "duplicates" ? "Совпадения источников"
            : profile === "specialist" && view === "quality" ? "Очередь вопросов без ответа"
            : "Вопросы по документам"}</h1>
          <p className="muted">{view === "wizard"
            ? "Пройдите опубликованный процесс по этапам и сверяйте действия с регламентом."
            : view === "contract"
              ? "Сверьте формулировки проекта с доступными и действующими положениями регламентов."
            : profile === "specialist" && view === "metadata"
            ? "Проверяйте предложения по документам и применяйте подтверждённые данные к редакциям."
            : profile === "specialist" && view === "processes"
              ? "Проверьте факты и цитаты этапов до отдельной публикации."
              : profile === "specialist" && view === "duplicates"
                ? "Проверяйте одинаковое содержимое с учётом владельца, происхождения и ACL."
                : profile === "specialist" && view === "quality"
                  ? "Просматривайте вопросы, которым нужны дополнительные основания или экспертная проверка."
              : "Узнайте, кто подписывает агентский договор на нужную дату."}</p>
        </header>
        {expired && <p className="problem" role="alert">Сессия истекла. Войдите снова.</p>}
        {logoutError && <p className="problem" role="alert">{logoutError}</p>}
        {profile ? (
          <>
            <nav className="app-tabs" aria-label="Разделы приложения">
              <button type="button" className={view === "chat" ? "primary" : "secondary"}
                aria-pressed={view === "chat"} onClick={() => setView("chat")}>Вопросы</button>
              <button type="button" className={view === "wizard" ? "primary" : "secondary"}
                aria-pressed={view === "wizard"} onClick={() => setView("wizard")}>Мастер процесса</button>
              <button type="button" className={view === "contract" ? "primary" : "secondary"}
                aria-pressed={view === "contract"} onClick={() => setView("contract")}>Проверка договора</button>
              {profile === "specialist" && <>
              <button type="button" className={view === "metadata" ? "primary" : "secondary"}
                aria-pressed={view === "metadata"} onClick={() => setView("metadata")}>Проверка метаданных</button>
              <button type="button" className={view === "processes" ? "primary" : "secondary"}
                aria-pressed={view === "processes"} onClick={() => setView("processes")}>Этапы процессов</button>
              <button type="button" className={view === "duplicates" ? "primary" : "secondary"}
                aria-pressed={view === "duplicates"} onClick={() => setView("duplicates")}>Источники и совпадения</button>
              <button type="button" className={view === "quality" ? "primary" : "secondary"}
                aria-pressed={view === "quality"} onClick={() => setView("quality")}>Очередь вопросов</button>
              </>}
            </nav>
            {view === "wizard" ? (
              <ProcessWizardWorkspace profile={profile} onSessionExpired={onSessionExpired} />
            ) : view === "contract" ? (
              <ContractReviewWorkspace profile={profile} onSessionExpired={onSessionExpired} />
            ) : profile === "specialist" && view === "metadata" ? (
              <MetadataReviewWorkspace onSessionExpired={onSessionExpired} />
            ) : profile === "specialist" && view === "processes" ? (
              <ProcessStageReviewWorkspace onSessionExpired={onSessionExpired} />
            ) : profile === "specialist" && view === "duplicates" ? (
              <DuplicateReviewWorkspace onSessionExpired={onSessionExpired} />
            ) : profile === "specialist" && view === "quality" ? (
              <QualityQueue onSessionExpired={onSessionExpired} />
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
