import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { ServiceRow } from '../types';
import { pct, usd, usdCompact } from '../format';
import { AXIS_TEXT, GRID_COLOR, SAVINGS_COLOR, SPEND_COLOR } from '../theme';

interface TipProps {
  active?: boolean;
  payload?: Array<{ payload: ServiceRow }>;
}

function Tip({ active, payload }: TipProps) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="tooltip">
      <div className="tooltip-title">{r.service}</div>
      <div className="tooltip-row"><span className="dot" style={{ background: SPEND_COLOR }} />Spend<b>{usd(r.monthly_spend)}</b></div>
      <div className="tooltip-row"><span className="dot" style={{ background: SAVINGS_COLOR }} />Savings<b>{usd(r.monthly_savings)}</b></div>
      <div className="tooltip-muted">{pct(r.share_pct)} of spend · {pct(r.savings_pct)} reducible · {r.findings_count} findings</div>
    </div>
  );
}

const legendText = (value: string) => <span style={{ color: AXIS_TEXT }}>{value}</span>;

export default function ServiceChart({ services, onSelect }: { services: ServiceRow[]; onSelect?: (s: string) => void }) {
  const height = Math.max(320, services.length * 42 + 60);
  return (
    <div className="card chart-card">
      <div className="card-head">
        <div>
          <h3>Spend vs. identified savings by service</h3>
          <p className="muted">Audit month, net of credits. Click a service to filter findings.</p>
        </div>
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={services} layout="vertical" margin={{ top: 4, right: 24, bottom: 4, left: 8 }} barGap={2} barCategoryGap="24%">
          <CartesianGrid horizontal={false} stroke={GRID_COLOR} />
          <XAxis type="number" tickFormatter={usdCompact} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
          <YAxis type="category" dataKey="service" width={124} tick={{ fill: AXIS_TEXT, fontSize: 12 }} axisLine={false} tickLine={false} />
          <Tooltip content={<Tip />} cursor={{ fill: 'rgba(37,125,224,0.06)' }} />
          <Legend iconType="square" wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
          <Bar dataKey="monthly_spend" name="Monthly spend" fill={SPEND_COLOR} radius={[0, 4, 4, 0]} maxBarSize={16}
               isAnimationActive={false} cursor={onSelect ? 'pointer' : 'default'}
               onClick={(d) => onSelect?.((d as unknown as { payload: ServiceRow }).payload?.service ?? (d as unknown as ServiceRow).service)} />
          <Bar dataKey="monthly_savings" name="Identified savings" fill={SAVINGS_COLOR} radius={[0, 4, 4, 0]} maxBarSize={16}
               isAnimationActive={false} cursor={onSelect ? 'pointer' : 'default'}
               onClick={(d) => onSelect?.((d as unknown as { payload: ServiceRow }).payload?.service ?? (d as unknown as ServiceRow).service)} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
