import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { UsageStats } from "../../types/system";
import { DayBars, RankBars } from "../charts";
import { Card } from "./ui";

export function UsageCard({ transport }: { transport: AetherTransport }) {
  const [stats, setStats] = useState<UsageStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    transport.getUsageStats!().then(
      (next) => !cancelled && setStats(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać statystyk."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);
  const days = (key: "requests" | "tokens" | "focus_minutes") =>
    stats!.days.map((item) => ({ day: item.day, value: item[key] }));

  return (
    <Card
      testId="usage-card"
      title="Użycie w ostatnich 14 dniach"
      description="Liczone lokalnie: tylko liczby i nazwy, bez treści pytań."
    >
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
      {stats && (
        <>
          <DayBars title="Zapytania do Gemini" unit="zapytań" days={days("requests")} />
          <DayBars title="Tokeny Gemini" unit="tokenów" days={days("tokens")} />
          <DayBars title="Czas skupienia" unit="min" days={days("focus_minutes")} />
          <div className="space-y-2">
            <p className="font-medium">Najczęściej używane</p>
            {stats.top.length > 0 ? (
              <RankBars items={stats.top.map((item) => ({ name: item.title ?? item.name, value: item.uses }))} />
            ) : (
              <p className="text-[#F2F2F5]/60">Lista pojawi się po użyciu pierwszych wtyczek i narzędzi.</p>
            )}
          </div>
        </>
      )}
    </Card>
  );
}
