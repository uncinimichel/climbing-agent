// Which service answers the agents: the Claude subscription or Amazon Bedrock on AWS
// (models.status, models.choose). Shown on the Agents screen and in every start dialog.
import { call } from './api.js';
import { h, clear, toast } from './dom.js';

export async function modelSwitch({ onChange } = {}) {
  const box = h('div', { class: 'model-switch', dataset: { modelSwitch: '' } });
  let s = await call('models.status', {}).catch(() => null);
  if (!s) return null;
  const draw = () => {
    const aws = s.backend === 'bedrock';
    clear(box).append(
      h('div', { class: 'seg', role: 'group', 'aria-label': 'Who answers the agents' }, s.choices.map(c => h('button', {
        type: 'button', dataset: { backend: c.id }, class: c.id === s.backend ? 'on' : '', 'aria-pressed': String(c.id === s.backend), title: c.why,
        onclick: async () => {
          if (c.id === s.backend) return;
          try { s = await call('models.choose', { backend: c.id }); draw(); toast(`The agents now use: ${s.label}`); onChange && onChange(s); } catch (e) { toast(e.message, true); }
        } }, c.label))),
      h('p', { class: 'muted', style: { margin: '6px 0 0', fontSize: '12.5px' } }, aws
        ? `Every agent runs on Claude Sonnet 5.6 and is paid per use on AWS: about $${s.bedrock.spent_today_usd.toFixed(2)} of today's $${s.bedrock.daily_limit_usd.toFixed(2)} limit used${s.bedrock.monthly_limit_usd != null ? `, and $${s.bedrock.spent_this_month_usd.toFixed(2)} of this month's $${s.bedrock.monthly_limit_usd.toFixed(2)}` : ''} (this app's estimate).`
        : 'Every agent uses your Claude subscription.', ' Each service has its own tests and gates.'),
      ...s.choices.filter(c => !c.ready).map(c => h('p', { class: 'note', style: { margin: '6px 0 0' } }, h('b', {}, `${c.label}: `), c.why)));
  };
  draw();
  return box;
}
