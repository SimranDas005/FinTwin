import { useEffect, useRef, useState } from "react";

interface WakeUpScreenProps {
  onReady: () => void;
}

const HEALTH_URL =
  (import.meta.env.VITE_API_BASE_URL ?? "/api") + "/health";

export default function WakeUpScreen({ onReady }: WakeUpScreenProps) {
  const [status, setStatus] = useState<"polling" | "stalled" | "ready">("polling");
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const stallTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const startPolling = () => {
    setStatus("polling");

    intervalRef.current = setInterval(async () => {
      try {
        const res = await fetch(HEALTH_URL);
        if (res.ok) {
          clearInterval(intervalRef.current!);
          clearTimeout(stallTimerRef.current!);
          setStatus("ready");
          setTimeout(onReady, 600);
        }
      } catch {
        // backend not reachable yet — keep polling
      }
    }, 3000);

    stallTimerRef.current = setTimeout(() => {
      setStatus("stalled");
    }, 90000);
  };

  useEffect(() => {
    startPolling();
    return () => {
      if (intervalRef.current) clearInterval(intervalRef.current);
      if (stallTimerRef.current) clearTimeout(stallTimerRef.current);
    };
  }, []);

  const handleRetry = () => {
    if (intervalRef.current) clearInterval(intervalRef.current);
    if (stallTimerRef.current) clearTimeout(stallTimerRef.current);
    startPolling();
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background">
      <div className="flex flex-col items-center gap-8 text-center animate-fade-in px-4">
        <div className="flex items-center gap-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary shadow-lg shadow-primary/25">
            <svg
              className="h-5 w-5 text-primary-foreground"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
              />
            </svg>
          </div>
          <span className="text-xl font-bold text-foreground">FinTwin</span>
        </div>

        {status === "polling" && (
          <>
            <div className="flex flex-col items-center gap-3">
              <div className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full bg-primary animate-bounce" style={{ animationDelay: "0ms" }} />
                <span className="h-2.5 w-2.5 rounded-full bg-primary animate-bounce" style={{ animationDelay: "150ms" }} />
                <span className="h-2.5 w-2.5 rounded-full bg-primary animate-bounce" style={{ animationDelay: "300ms" }} />
              </div>
              <p className="text-lg font-medium text-foreground">Starting FinTwin...</p>
              <p className="text-sm text-muted-foreground max-w-sm">
                This may take up to a minute on the first visit while the server wakes up.
              </p>
            </div>
          </>
        )}

        {status === "stalled" && (
          <div className="flex flex-col items-center gap-4 animate-fade-in">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-warning/10">
              <svg
                className="h-7 w-7 text-warning"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z"
                />
              </svg>
            </div>
            <p className="text-lg font-medium text-foreground">Server is taking longer than expected</p>
            <p className="text-sm text-muted-foreground max-w-sm">
              The backend might still be starting up. You can wait or try again.
            </p>
            <button
              onClick={handleRetry}
              className="btn-primary !w-auto !px-8 mt-2"
            >
              Retry
            </button>
          </div>
        )}

        {status === "ready" && (
          <div className="flex flex-col items-center gap-3 animate-fade-in">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-success/10">
              <svg
                className="h-7 w-7 text-success"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path strokeLinecap="round" strokeLinejoin="round" d="M4.5 12.75l6 6 9-13.5" />
              </svg>
            </div>
            <p className="text-lg font-medium text-foreground">Server is ready!</p>
          </div>
        )}
      </div>
    </div>
  );
}
