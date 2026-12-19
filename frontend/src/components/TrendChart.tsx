import { useMemo, useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Timeseries } from '../types';
import { monthLabel, shortDate, usd, usdCompact } from '../format';
import { AXIS_TEXT, GRID_COLOR, colorFor } from '../theme';

interface TipProps {
  active?: boolean;
  label?: string | number;
  payload?: Array<{ name?: string | number; value?: number | string; color?: string }>;
  mode: 'daily' | 'monthly';
}

function Tip({ active, label, payload, mode }: TipProps) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((a, p) => a + Number(p.value ?? 0), 0);
  const rows = [...payload].sort((a, b) => Number(b.value) - Number(a.value));
  return (
    <div className="tooltip">
      <div className="tooltip-title">{mode === 'daily' ? shortDate(String(label)) : monthLabel(String(label))} · {usd(total)}</div>
      {rows.map((p) => (
        <div key={String(p.name)} className="tooltip-row">
          <span className="dot" style={{ background: p.color }} />
          {p.name}
          <b>{usd(Number(p.value))}</b>
        </div>
      ))}
    </div>
  );
}

export default function TrendChart({ ts }: { ts: Timeseries }) {
  const [mode, setMode] = useState<'daily' | 'monthly'>('daily');
  const series = useMemo(() => [...ts.services].reverse(), [ts.services]); // largest at the bottom of the stack
  return (
    <div className="card chart-card">
      <div className="card-head">
        <div>
          <h3>Spend trend by service</h3>
          <p className="muted">{mode === 'daily' ? 'Daily net cost, stacked (91 days)' : 'Monthly net cost, stacked'}</p>
        </div>
        <div className="segmented" role="group" aria-label="Granularity">
          {(['daily', 'monthly'] as const).map((m) => (
            <button key={m} className={mode === m ? 'active' : ''} onClick={() => setMode(m)}>{m === 'daily' ? 'Daily' : 'Monthly'}</button>
          ))}
        </div>
      </div>
      <ResponsiveContainer width="100%" height={370}>
        {mode === 'daily' ? (
          <AreaChart data={ts.daily} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={GRID_COLOR} />
            <XAxis dataKey="date" tickFormatter={shortDate} minTickGap={36} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={usdCompact} width={52} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
            <Tooltip content={<Tip mode="daily" />} />
            {series.map((s) => (
              <Area key={s} type="monotone" dataKey={s} stackId="1" stroke="#fff" strokeWidth={1}
                    fill={colorFor(s)} fillOpacity={0.9} isAnimationActive={false} />
            ))}
          </AreaChart>
        ) : (
          <BarChart data={ts.monthly} margin={{ top: 8, right: 16, bottom: 0, left: 0 }} barCategoryGap="35%">
            <CartesianGrid vertical={false} stroke={GRID_COLOR} />
            <XAxis dataKey="month" tickFormatter={monthLabel} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
            <YAxis tickFormatter={usdCompact} width={52} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
            <Tooltip content={<Tip mode="monthly" />} cursor={{ fill: 'rgba(37,125,224,0.06)' }} />
            {series.map((s, i) => (
              <Bar key={s} dataKey={s} stackId="m" fill={colorFor(s)} stroke="#fff" strokeWidth={1}
                   radius={i === series.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} maxBarSize={90} isAnimationActive={false} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
      <ul className="html-legend" aria-label="Legend">
        {ts.services.map((s) => (
          <li key={s}><span className="dot" style={{ background: colorFor(s) }} />{s}</li>
        ))}
      </ul>
    </div>
  );
}
