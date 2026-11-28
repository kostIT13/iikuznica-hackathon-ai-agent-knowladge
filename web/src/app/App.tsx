import { useCallback, useState, type ReactNode } from "react";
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

type View = "chat" | "wizard" | "contract" | "metadata" | "processes" | "duplicates" | "quality";
type NavigationItem = { id: View; label: string; icon: string };

const PROFILE_NAMES: Record<Profile, string> = { employee: "Сотрудник", specialist: "Специалист" };
const staticDemo = import.meta.env.VITE_STATIC_DEMO === "true";
const DEMO_STAND_URL = "https://perceptive-learning-production-f9cef881.up.railway.app/";
const LOCAL_RUN_URL = "https://github.com/kostIT13/AI-kuznica-corp-docs#локальный-запуск";
const COMMON_ITEMS: NavigationItem[] = [
  { id: "chat", label: "Вопросы по документам", icon: "search" },
  { id: "wizard", label: "Мастер процесса", icon: "flow" },
  { id: "contract", label: "Проверка договора", icon: "document" },
];
const SPECIALIST_ITEMS: NavigationItem[] = [
  { id: "metadata", label: "Проверка метаданных", icon: "sliders" },
  { id: "processes", label: "Этапы процессов", icon: "flow" },
  { id: "duplicates", label: "Источники и совпадения", icon: "layers" },
  { id: "quality", label: "Очередь вопросов", icon: "inbox" },
];

const PAGE_COPY: Record<View, { title: string; description: string; eyebrow: string }> = {
  chat: { title: "Вопросы по документам", description: "Находите точные ответы в регламентах и сразу проверяйте основания.", eyebrow: "Рабочее пространство" },
  wizard: { title: "Мастер процесса", description: "Пройдите опубликованный процесс по этапам и сверяйте действия с регламентом.", eyebrow: "Рабочее пространство" },
  contract: { title: "Проверка договора", description: "Сверьте формулировки проекта с доступными и действующими положениями регламентов.", eyebrow: "Анализ документов" },
  metadata: { title: "Проверка метаданных", description: "Проверяйте предложения по документам и применяйте подтверждённые данные к редакциям.", eyebrow: "Экспертная зона" },
  processes: { title: "Проверка этапов процессов", description: "Проверьте факты и цитаты этапов до отдельной публикации.", eyebrow: "Экспертная зона" },
  duplicates: { title: "Совпадения источников", description: "Сверяйте одинаковое содержимое с учётом владельца, происхождения и прав доступа.", eyebrow: "Экспертная зона" },
  quality: { title: "Очередь вопросов", description: "Разбирайте вопросы, которым нужны дополнительные основания или экспертная проверка.", eyebrow: "Экспертная зона" },
};

function Icon({ name }: { name: string }) {
  const paths: Record<string, ReactNode> = {
    search: <><circle cx="10.8" cy="10.8" r="6.6" /><path d="m16 16 4.5 4.5" /></>,
    flow: <><rect x="3.5" y="3.5" width="6" height="6" rx="1.5" /><rect x="14.5" y="14.5" width="6" height="6" rx="1.5" /><path d="M9.5 6.5h3a3 3 0 0 1 3 3v5" /><path d="m13.5 12.5 2 2 2-2" /></>,
    document: <><path d="M6 3.5h8l4 4v13H6z" /><path d="M14 3.5v5h5M9 13h6M9 16.5h6" /></>,
    sliders: <><path d="M4 6h16M4 12h16M4 18h16" /><circle cx="9" cy="6" r="2" /><circle cx="15" cy="12" r="2" /><circle cx="10" cy="18" r="2" /></>,
    layers: <><path d="m12 3 9 5-9 5-9-5z" /><path d="m3 12 9 5 9-5M3 16l9 5 9-5" /></>,
    inbox: <><path d="M4 4h16l1 12H3z" /><path d="M3.5 13h5l1.5 3h4l1.5-3h5" /><path d="M12 4v6m-2-2 2 2 2-2" /></>,
    pulse: <><path d="M3 12h4l2.3-6.5L14 19l2.5-7H21" /><path d="M4 4h16v16H4z" /></>,
  };
  return <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{paths[name] ?? paths.document}</svg>;
}

export function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [view, setView] = useState<View>("chat");
  const [expired, setExpired] = useState(false);
  const [activity, setActivity] = useState(0);
  const [logoutError, setLogoutError] = useState("");
  const onActivity = useCallback(() => setActivity((previous) => previous + 1), []);
  const navigateTo = useCallback((next: View) => {
    setView(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);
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

  const items = profile === "specialist" ? [...COMMON_ITEMS, ...SPECIALIST_ITEMS] : COMMON_ITEMS;
  const page = PAGE_COPY[view];

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <a className="brand" href="#main" aria-label="ИИ Кузница — к началу">
            <span className="brand-mark" aria-hidden="true"><span>К</span><i /></span>
            <span className="brand-copy"><strong>ИИ Кузница</strong><small>корпоративный помощник</small></span>
          </a>
          <div className="topbar-right">
            <span className="environment-pill"><span />{staticDemo ? "Статичный показ" : "Демо-среда"}</span>
            {profile && <div className="account">
              <span className="avatar" aria-hidden="true">{PROFILE_NAMES[profile].slice(0, 1)}</span>
              <span className="account-copy"><strong>{PROFILE_NAMES[profile]}</strong><small>Текущая сессия</small></span>
              <button type="button" className="secondary logout-button" onClick={() => void signOut()}>Выйти</button>
            </div>}
          </div>
        </div>
      </header>

      {!staticDemo && <aside className="jury-notice shell" aria-label="Информация для жюри">
        <div>
          <strong>Информация для жюри</strong>
          <p>В онлайн-стенде часть сценариев пока работает не полностью. Для более полного показа запустите проект локально — инструкция есть в README.</p>
        </div>
        <a href={LOCAL_RUN_URL} target="_blank" rel="noreferrer">Локальный запуск <span aria-hidden="true">↗</span></a>
      </aside>}

      {profile ? (
        <div className="app-layout shell">
          <aside className="sidebar" aria-label="Навигация приложения">
            <div className="sidebar-label">РАБОЧЕЕ МЕСТО</div>
            <nav className="app-tabs" aria-label="Разделы приложения">
              <div className="nav-group">
                <span className="nav-group-label">Помощник</span>
                {items.slice(0, 3).map((item) => <NavButton key={item.id} item={item} active={view === item.id} onClick={() => navigateTo(item.id)} />)}
              </div>
              {profile === "specialist" && <div className="nav-group specialist-nav">
                <span className="nav-group-label">Экспертная зона</span>
                {items.slice(3).map((item) => <NavButton key={item.id} item={item} active={view === item.id} onClick={() => navigateTo(item.id)} />)}
              </div>}
            </nav>
            <div className="sidebar-bottom">
              <div className="privacy-note"><span aria-hidden="true">✳</span><p><strong>Поиск с проверкой доступа</strong><small>Ответы со ссылками на источники и редакции.</small></p></div>
              <LocalObservabilityLinks />
              <ServiceHealth />
            </div>
          </aside>

          <main className="main-content" id="main">
            <header className="page-heading">
              <div><p className="eyebrow">{page.eyebrow}</p><h1>{page.title}</h1><p className="muted">{page.description}</p></div>
              <div className="page-meta"><span className="live-dot" />Сессия активна</div>
            </header>
            {expired && <p className="problem alert-banner" role="alert">Сессия истекла. Войдите снова.</p>}
            {logoutError && <p className="problem alert-banner" role="alert">{logoutError}</p>}
            <div className="page-content" key={view}>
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
                <ChatWorkspace profile={profile} onSessionExpired={onSessionExpired} onActivity={onActivity} />
              </>}
            </div>
          </main>
        </div>
      ) : (
        <main className="login-shell shell" id="main">
          <div className="login-intro"><p className="eyebrow">Внутренние знания — в одном месте</p><h1>Найдите ответ.<br /><span>Проверьте источник.</span></h1><p>Помощник по корпоративным документам, процессам и договорным правилам.</p><div className="login-benefits"><span><b>01</b> Поиск по смыслу и точным реквизитам</span><span><b>02</b> Ответы с цитатами и датами редакций</span><span><b>03</b> Доступ с учётом роли пользователя</span></div></div>
          <div className="login-card-wrap">
            {expired && <p className="problem alert-banner" role="alert">Сессия истекла. Войдите снова.</p>}
            {logoutError && <p className="problem alert-banner" role="alert">{logoutError}</p>}
            {staticDemo ? <section className="login panel" aria-labelledby="static-title">
              <h2 id="static-title">GitHub Pages: статическая версия</h2>
              <p className="muted">На GitHub Pages backend не запущен, поэтому вход и запросы здесь недоступны. Онлайн-стенд работает частично; для более полного показа используйте локальный запуск проекта.</p>
              <div className="static-demo-actions">
                <a className="button primary" href={DEMO_STAND_URL} target="_blank" rel="noreferrer">Открыть онлайн-стенд <span aria-hidden="true">↗</span></a>
                <a href={LOCAL_RUN_URL} target="_blank" rel="noreferrer">Инструкция по локальному запуску</a>
              </div>
            </section> : <>
              <DemoLogin onSignIn={(nextProfile) => { setExpired(false); setView("chat"); setProfile(nextProfile); }} />
              <p className="login-caption">Доступ предоставляется организатором демо-стенда</p>
            </>}
          </div>
          <div className="login-health"><ServiceHealth /></div>
        </main>
      )}
    </>
  );
}

function NavButton({ item, active, onClick }: { item: NavigationItem; active: boolean; onClick: () => void }) {
  return <button type="button" className={`nav-item${active ? " is-active" : ""}`} aria-current={active ? "page" : undefined} onClick={onClick}>
    <Icon name={item.icon} /><span>{item.label}</span>{active && <span className="nav-indicator" aria-hidden="true" />}
  </button>;
}

function LocalObservabilityLinks() {
  const hostname = window.location.hostname;
  if (hostname !== "localhost" && hostname !== "127.0.0.1") return null;
  return <details className="local-tools">
    <summary><span><Icon name="pulse" />Инструменты стенда</span><small>локально</small></summary>
    <p>Ссылки открывают отдельные панели, если запущен observability Compose.</p>
    <div className="local-tools-links">
      <a href={`http://${hostname}:3001`} target="_blank" rel="noreferrer"><strong>Langfuse</strong><small>Трейсы и генерации</small><span aria-hidden="true">↗</span></a>
      <a href={`http://${hostname}:3003`} target="_blank" rel="noreferrer"><strong>Grafana</strong><small>Метрики и дашборды</small><span aria-hidden="true">↗</span></a>
      <a href={`http://${hostname}:9092`} target="_blank" rel="noreferrer"><strong>Prometheus</strong><small>Запросы и алерты</small><span aria-hidden="true">↗</span></a>
    </div>
  </details>;
}
