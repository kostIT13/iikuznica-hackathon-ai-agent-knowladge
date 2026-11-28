import { useEffect, useRef, useState, type FormEvent } from "react";
import { startSession } from "../api/session";
import type { Profile } from "../../../entities/session";
import { ApiError, errorText } from "../../../shared/api/http";

export function DemoLogin({ onSignIn }: { onSignIn: (profile: Profile) => void }) {
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const [pending, setPending] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current || !code) return;
    const controller = new AbortController();
    request.current = controller;
    setProblem("");
    setPending(true);
    try {
      const profile = await startSession(code, controller.signal);
      if (!controller.signal.aborted) onSignIn(profile);
    } catch (error) {
      if (controller.signal.aborted) return;
      setProblem(error instanceof ApiError && error.status === 401
        ? "Код доступа не подошёл."
        : error instanceof ApiError && error.status === 404
          ? "Демо-доступ не настроен на сервере."
          : errorText(error));
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <section className="login panel" aria-labelledby="login-title">
      <h2 id="login-title">Вход на демо-стенд</h2>
      <form onSubmit={(event) => void submit(event)}>
        <label htmlFor="demo-code">Код доступа</label>
        <input
          id="demo-code" type="password" value={code}
          onChange={(event) => setCode(event.target.value)}
          required maxLength={250} disabled={pending} autoComplete="off"
        />
        <div className="demo-code-list" aria-label="Демо-коды для жюри">
          <span>Коды для жюри — нажмите, чтобы подставить:</span>
          <button type="button" className="demo-code-button" disabled={pending} aria-pressed={code === "demo-employee"} onClick={() => { setCode("demo-employee"); setProblem(""); }}>
            <span>Сотрудник</span><code>demo-employee</code>
          </button>
          <button type="button" className="demo-code-button" disabled={pending} aria-pressed={code === "demo-specialist"} onClick={() => { setCode("demo-specialist"); setProblem(""); }}>
            <span>Специалист</span><code>demo-specialist</code>
          </button>
        </div>
        {problem && <p className="problem" role="alert">{problem}</p>}
        <button type="submit" className="primary" disabled={pending}>
          {pending ? "Входим…" : "Войти"}
        </button>
      </form>
    </section>
  );
}
