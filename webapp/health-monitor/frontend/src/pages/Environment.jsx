import { useEffect, useMemo, useState } from "react";
import {
  LineChart, Line, XAxis, YAxis, Tooltip, Legend, ReferenceArea,
  ResponsiveContainer, CartesianGrid
} from "recharts";
import MetricCard from "../components/MetricCard";
import { api } from "../api";
import { useInterval } from "../hooks/useInterval";

const REFRESH_MS = 60 * 1000;
const TZ = "Europe/Warsaw";

function fmt(val, dec = 1) {
  if (val == null) return null;
  return Number(val).toFixed(dec);
}
function hhmm(ms) {
  return new Date(ms).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
}
function dateTime(iso) {
  return new Date(iso).toLocaleString("pl-PL", {
    day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: TZ,
  });
}

// Odczyty z API → punkty wykresu. Przerwa w odczytach dłuższa niż 5 min dostaje
// pusty punkt, żeby linia się urwała zamiast łączyć brzegi luki.
export function buildChartData(readings) {
  const out = [];
  for (const r of readings) {
    const t = new Date(r.ts).getTime();
    if (out.length && t - out[out.length - 1].t > 5 * 60 * 1000) {
      out.push({ t: t - 60 * 1000, "Temperatura": null, "Wilgotność": null, "Ciśnienie": null });
    }
    out.push({
      t,
      "Temperatura": r.temperature != null ? Number(r.temperature) : null,
      "Wilgotność": r.humidity != null ? Number(r.humidity) : null,
      "Ciśnienie": r.pressure != null ? Number(r.pressure) : null,
    });
  }
  return out;
}

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "var(--surface2)", border: "1px solid var(--border)",
                  borderRadius: 8, padding: "8px 12px", fontSize: "0.8rem" }}>
      <div style={{ color: "var(--muted)", marginBottom: 4 }}>
        {typeof label === "number" ? hhmm(label) : label}
      </div>
      {payload.map(p => (
        <div key={p.dataKey} style={{ color: p.stroke }}>
          {p.name}: <strong>{p.value}</strong>
        </div>
      ))}
    </div>
  );
};

export default function Environment() {
  const [latest, setLatest] = useState(null);
  const [night, setNight] = useState("");
  const [day, setDay] = useState(null);
  const [nightly, setNightly] = useState([]);
  const [loading, setLoading] = useState(true);

  function loadDay(n) {
    return api.getEnvironment(n ? { night: n } : {}).then(d => {
      setDay(d);
      if (!n && d.night) setNight(d.night);
    }).catch(() => {});
  }
  function loadSummary() {
    return Promise.all([
      api.getEnvironmentLatest().then(setLatest),
      api.getEnvironmentNightly({ days: 120 }).then(setNightly),
    ]).catch(() => {});
  }

  useEffect(() => {
    Promise.all([loadSummary(), loadDay("")]).finally(() => setLoading(false));
  }, []);

  useInterval(loadSummary, REFRESH_MS);

  function pickNight(value) {
    setNight(value);
    if (value) loadDay(value);
  }

  const readings = day?.readings || [];

  const chartData = useMemo(() => buildChartData(readings), [readings]);
  const nightStart = day?.night_start ? new Date(day.night_start).getTime() : null;
  const nightEnd = day?.night_end ? new Date(day.night_end).getTime() : null;

  const nightlyData = useMemo(() =>
    nightly.map(n => ({
      date: n.date.slice(5),
      "Śr.": Number(n.temp_mean),
      "Min": Number(n.temp_min),
      "Maks": Number(n.temp_max),
      "RH": Number(n.rh_mean),
    })),
    [nightly]
  );
  const selectedNight = nightly.find(n => n.date === night);

  const inputStyle = {
    background: "var(--surface2)", border: "1px solid var(--border)",
    borderRadius: 8, color: "var(--text)", fontFamily: "inherit",
    fontSize: "0.9rem", padding: "8px 10px", flex: 1,
  };
  const axis = { fill: "var(--muted)", fontSize: 11 };
  // Domena osi zaokrąglona do pełnych jednostek — przy całkowitych etykietach nie ma duplikatów
  const intDomain = pad => [min => Math.floor(min - pad), max => Math.ceil(max + pad)];

  if (loading) return <div className="empty">Ładowanie…</div>;

  if (!latest) {
    return (
      <div className="page">
        <div className="page-title">Środowisko 🌡️</div>
        <div className="empty">
          Brak odczytów z czujnika BME280.<br />
          Uruchom usługę sensors na Raspberry Pi (COMPOSE_PROFILES=sensors) — patrz README.
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-title">Środowisko 🌡️</div>

      <div className="metric-grid">
        <MetricCard icon="🌡️" label="Temperatura" color="var(--danger)"
          value={fmt(latest.temperature)} unit="°C" sub={dateTime(latest.ts)} />
        <MetricCard icon="💧" label="Wilgotność" color="var(--accent)"
          value={fmt(latest.humidity, 0)} unit="%" sub={dateTime(latest.ts)} />
        <MetricCard icon="🧭" label="Ciśnienie" color="var(--accent2)"
          value={fmt(latest.pressure, 0)} unit="hPa" sub={dateTime(latest.ts)} />
      </div>

      <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: "var(--gap)" }}>
        <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>Noc kończąca się</span>
        <input type="date" style={inputStyle} value={night}
          min={nightly[0]?.date} max={nightly[nightly.length - 1]?.date}
          onChange={e => pickNight(e.target.value)} />
      </div>

      {chartData.length === 0 ? (
        <div className="empty">Brak odczytów w tej dobie.</div>
      ) : (
        <>
          <div className="chart-wrap">
            <div className="card-title">Temperatura i wilgotność — 24 h (noc zacieniona)</div>
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={chartData} margin={{ top: 4, right: -10, bottom: 0, left: -20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                {nightStart && nightEnd && (
                  <ReferenceArea yAxisId="t" x1={nightStart} x2={nightEnd}
                    fill="var(--accent)" fillOpacity={0.12} />
                )}
                <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]}
                  tickFormatter={hhmm} tick={axis} />
                <YAxis yAxisId="t" domain={intDomain(0.5)} allowDecimals={false} tick={axis} unit="°" />
                <YAxis yAxisId="rh" orientation="right" domain={intDomain(2)} allowDecimals={false}
                  tick={axis} unit="%" />
                <Tooltip content={<CustomTooltip />} />
                <Legend wrapperStyle={{ fontSize: 11, color: "var(--muted)" }} />
                <Line yAxisId="t" type="monotone" dataKey="Temperatura" stroke="var(--danger)"
                  strokeWidth={2} dot={false} connectNulls={false} />
                <Line yAxisId="rh" type="monotone" dataKey="Wilgotność" stroke="var(--accent)"
                  strokeWidth={2} dot={false} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <div className="chart-wrap">
            <div className="card-title">Ciśnienie — 24 h</div>
            <ResponsiveContainer width="100%" height={140}>
              <LineChart data={chartData} margin={{ top: 4, right: 4, bottom: 0, left: -10 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]}
                  tickFormatter={hhmm} tick={axis} />
                <YAxis domain={intDomain(1)} allowDecimals={false} tick={axis} />
                <Tooltip content={<CustomTooltip />} />
                <Line type="monotone" dataKey="Ciśnienie" stroke="var(--accent2)" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </>
      )}

      {selectedNight && (
        <div className="metric-grid">
          <MetricCard icon="🌙" label="Noc: temp. śr." color="#9c8fff"
            value={fmt(selectedNight.temp_mean)} unit="°C"
            sub={`min ${fmt(selectedNight.temp_min)} · maks ${fmt(selectedNight.temp_max)}`} />
          <MetricCard icon="💧" label="Noc: RH śr." color="var(--accent)"
            value={fmt(selectedNight.rh_mean, 0)} unit="%" sub={`${fmt(selectedNight.p_mean, 0)} hPa`} />
        </div>
      )}

      {nightlyData.length > 0 && (
        <div className="chart-wrap">
          <div className="card-title">Agregaty nocne 23:00–7:00 — {nightlyData.length} nocy</div>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={nightlyData} margin={{ top: 4, right: -10, bottom: 0, left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
              <XAxis dataKey="date" tick={{ ...axis, fontSize: 10 }} />
              <YAxis yAxisId="t" domain={intDomain(0.5)} allowDecimals={false} tick={axis} unit="°" />
              <YAxis yAxisId="rh" orientation="right" domain={[30, 60]} tick={axis} unit="%" />
              <Tooltip content={<CustomTooltip />} />
              <Legend wrapperStyle={{ fontSize: 11, color: "var(--muted)" }} />
              <Line yAxisId="t" type="monotone" dataKey="Maks" stroke="var(--warn)" strokeDasharray="4 3" dot={false} />
              <Line yAxisId="t" type="monotone" dataKey="Śr." stroke="var(--danger)" strokeWidth={2} dot={false} />
              <Line yAxisId="t" type="monotone" dataKey="Min" stroke="#9c8fff" strokeDasharray="4 3" dot={false} />
              <Line yAxisId="rh" type="monotone" dataKey="RH" stroke="var(--accent)" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
