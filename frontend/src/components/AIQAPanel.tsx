import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle, ExternalLink, Globe, KeyRound, LoaderCircle, Play, ShieldCheck, Cpu, Settings } from 'lucide-react';
import { getAIQARun, resumeAIQARun, startAIQARun, stopAIQARun } from '../api';
import { getLLMConfig } from './SettingsDrawer';

type InputField = { key: string; label: string; input_type: string };
type Event = { step: number; at: string; action: string; message?: string; url?: string; title?: string; screenshot?: string | null; console_errors?: string[]; page_errors?: string[] };
type Run = {
  report_urls?: { html?: string; csv?: string; summary?: string };
  execution_engine?: string;
  evidence_summary?: { statements: string[]; explanation: string };
  bundle_url?: string | null;
  coupon_audit?: { row_count: number; submission_ready: boolean; review_required: string[]; rows: { store: string; offer: string; claim: string; coupon_code: string; classification: string | null; observed_result: string; tested_at: string | null; execution_status: string; blocker: string; missing: string[]; proof_candidates: { url: string; screenshot: string }[] }[] };
  run_id: string; scenario: string; provider: string; model: string; status: string; started_at: string;
  current_url: string; title: string; result: string; error: string;
  input_request?: { prompt: string; fields: InputField[]; manual_handoff?: boolean; can_resend_otp?: boolean } | null;
  events: Event[]; evidence: string[];
  verification?: Record<string, boolean>;
  verification_required?: Record<string, boolean>;
  test_plan?: { offer_count: number; count_assumption: boolean; stage_attempt_limit: number; authentication: string };
  workflow_stage?: string;
  offer_results?: { status: string; blocker: string; verification: Record<string, boolean>; offer: { advertised_claim?: string; coupon_code?: string; comparison_status?: string }; evidence: { step: number; screenshot: string }[] }[];
  offer_evidence?: { verdict?: { status: string; explanation: string }; before_coupon?: Record<string, number>; cart_amounts?: Record<string, number>; offer_type?: 'code' | 'automatic'; coupon_code?: string; advertised_claim?: string; coupon_result?: string; retailer_result?: string; expected_code_discount?: { kind: string; value: number; currency?: string }; actual_discount?: { kind: string; value: number; currency?: string }; promise_met?: boolean };
};

const exampleScenario = 'Test 2 eligible coupons per store from https://www.grabon.in/beardo-coupons/ and https://www.grabon.in/mcaffeine-coupons/ . Capture the exact codes and expanded terms. Follow the retailer links and use qualified products meeting the category and minimum purchase requirements. Use a fresh cart per coupon. Apply each code once and record acceptance or rejection and the coupon-specific discount. Reach the actual checkout delivery-address form and check that any accepted coupon remains applied. Ask for tester phone or OTP when required. Do not enter an address, register, order or pay. Save CSV, linked screenshots and a factual summary separating advertised, accepted, applied, blocked and unverified results.';

export function AIQAPanel() {
  const [scenario, setScenario] = useState(exampleScenario);
  const [productUrl, setProductUrl] = useState('');
  const [run, setRun] = useState<Run | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [inputValues, setInputValues] = useState<Record<string, string>>({});
  const polling = useRef(false);

  useEffect(() => {
    const savedRunId = new URLSearchParams(window.location.search).get('run');
    if (savedRunId && /^[0-9a-f-]{36}$/i.test(savedRunId)) {
      getAIQARun(savedRunId).then(setRun).catch(() => setError('Could not load the linked run report'));
    }
  }, []);

  useEffect(() => {
    if (!run || ['completed', 'failed', 'blocked', 'cancelled', 'step_limit', 'input_timeout'].includes(run.status)) return;
    const timer = window.setInterval(async () => {
      if (polling.current) return;
      polling.current = true;
      try { setRun(await getAIQARun(run.run_id)); }
      catch (err: any) { setError(err?.response?.data?.detail || err?.message || 'Could not read run status'); }
      finally { polling.current = false; }
    }, 1500);
    return () => window.clearInterval(timer);
  }, [run?.run_id, run?.status]);

  const start = async () => {
    setLoading(true); setError(''); setRun(null); setInputValues({});
    try { setRun(await startAIQARun(scenario)); }
    catch (err: any) { setError(err?.response?.data?.detail || err?.message || 'Could not start AI QA run'); }
    finally { setLoading(false); }
  };

  const resume = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!run?.input_request) return;
    setLoading(true); setError('');
    try {
      const values = run.input_request.manual_handoff ? { continue: 'continue' } : inputValues;
      setRun(await resumeAIQARun(run.run_id, values));
      setInputValues({});
    } catch (err: any) { setError(err?.response?.data?.detail || err?.message || 'Could not resume this run'); }
    finally { setLoading(false); }
  };

  const resendOTP = async () => {
    if (!run) return;
    setLoading(true); setError('');
    try { setRun(await resumeAIQARun(run.run_id, { __action: 'resend_otp' })); }
    catch (err: any) { setError(err?.response?.data?.detail || err?.message || 'Could not request another OTP'); }
    finally { setLoading(false); }
  };

  const quitRun = async () => {
    if (!run) return;
    setLoading(true); setError('');
    try { setRun(await stopAIQARun(run.run_id)); setInputValues({}); }
    catch (err: any) { setError(err?.response?.data?.detail || err?.message || 'Could not quit this run'); }
    finally { setLoading(false); }
  };

  const artifactUrl = (path: string) => `http://localhost:8000${path}`;
  const active = run && !['completed', 'failed', 'blocked', 'cancelled', 'step_limit', 'input_timeout'].includes(run.status);
  const downloadAudit = () => {
    if (!run?.coupon_audit) return;
    const cell = (value: unknown) => {
      let text = String(value ?? '');
      if (/^[=+@\-]/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    };
    const rows = [['Store', 'Offer', 'Claim', 'Code', 'Classification', 'Observed result', 'Tested at', 'Execution status', 'Blocker', 'Proof', 'Missing evidence'],
      ...run.coupon_audit.rows.map(row => [row.store, row.offer, row.claim, row.coupon_code, row.classification || 'Needs review', row.observed_result, row.tested_at, row.execution_status, row.blocker, row.proof_candidates.map(item => new URL(item.screenshot, 'http://127.0.0.1:8000').href).join(' | '), row.missing.join('; ')])];
    const url = URL.createObjectURL(new Blob(['\uFEFF' + rows.map(row => row.map(cell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a'); link.href = url; link.download = `coupon-audit-${run.run_id}.csv`; link.click(); URL.revokeObjectURL(url);
  };

  return <div>
    <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}><Globe size={18} color="var(--feuji-red)" /><strong>AI QA Agent</strong></div>
    <p style={{ margin: '0 0 14px', color: 'var(--text-muted)', fontSize: 12.5, lineHeight: 1.6 }}>
      Describe a website workflow in plain language. The agent uses your configured model to inspect pages, choose browser actions, verify visible outcomes, and capture a timestamped screenshot after each step. It pauses when a sign-in form needs tester input.
    </p>
    <div style={{ display: 'flex', gap: 7, alignItems: 'flex-start', padding: 10, marginBottom: 12, borderRadius: 7, background: 'var(--bg-secondary)', color: 'var(--text-muted)', fontSize: 11.5, lineHeight: 1.5 }}>
      <ShieldCheck size={15} color="var(--accent-green)" style={{ flexShrink: 0, marginTop: 1 }} />
      Passwords and tester-entered values stay out of the model prompt, execution log, and screenshots. A run never places an order or submits payment. The selected model provider may have its own usage costs.
    </div>
    <div style={{
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      padding: '10px 14px',
      marginBottom: 14,
      borderRadius: 8,
      border: '1px solid var(--border)',
      background: 'var(--bg-secondary)',
      flexWrap: 'wrap',
      gap: 10,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
        <Cpu size={16} color="var(--feuji-red)" />
        <span>
          <strong>General-workflow AI Provider:</strong> <span style={{ textTransform: 'uppercase', color: 'var(--feuji-red)', fontWeight: 700 }}>{getLLMConfig().provider}</span>
          <span style={{ margin: '0 6px', color: 'var(--text-muted)' }}>|</span>
          <strong>Model:</strong> <code>{getLLMConfig().model}</code>
        </span>
      </div>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        onClick={() => window.dispatchEvent(new CustomEvent('open-perfsight-settings'))}
        style={{
          fontSize: 12,
          fontWeight: 600,
          color: 'var(--feuji-red)',
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          padding: '5px 12px',
          border: '1.5px solid rgba(224,64,30,0.3)',
          borderRadius: 7,
          background: 'rgba(224,64,30,0.06)',
          cursor: 'pointer',
        }}
      >
        <Settings size={13} /> Configure AI Keys & Models
      </button>
    </div>

    <label htmlFor="ai-qa-scenario" style={{ display: 'block', marginBottom: 5, fontSize: 12, fontWeight: 600 }}>What should the tester do?</label>
    <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
      <input aria-label="GrabOn offer URL" placeholder="Paste one GrabOn offer URL" value={productUrl} disabled={!!active} onChange={event => setProductUrl(event.target.value)} style={{ flex: 1, padding: 8 }} />
      <button type="button" className="btn btn-ghost" disabled={!!active || !/^https?:\/\//i.test(productUrl.trim())} onClick={() => setScenario(`Check this GrabOn offer: ${productUrl.trim()} . Capture the exact coupon and terms. Follow the retailer link, select an eligible product and sufficient quantity to meet the minimum spend. Apply the captured code once. Verify the retailer response and actual discount against the advertised terms. Report the coupon verdict with screenshots. Pause for authentication assistance. Do not order or pay.`)}>Use coupon test</button>
    </div>
    <div style={{ display: 'flex', gap: 8, marginBottom: 8, fontSize: 12 }}>
      <button className="btn btn-ghost" type="button" disabled={!!active} onClick={() => setScenario(exampleScenario)}>Two-store coupon test</button>
      <button className="btn btn-ghost" type="button" disabled={!!active} onClick={() => setScenario('Test 2 eligible coupons BEARD10 and BEARDO10 from https://www.grabon.in/beardo-coupons/ . Use the qualified skin-care and fragrance products meeting the captured terms. Apply each code once in a fresh cart, record acceptance or rejection and actual coupon savings, then reach the checkout delivery-address form. Ask for tester phone or OTP when needed. Do not enter addresses, register, order or pay. Export CSV, screenshots and an evidence-based summary.')}>Beardo coupons</button>
      <button className="btn btn-ghost" type="button" disabled={!!active} onClick={() => setScenario('Test 2 eligible coupons NEW20 and GET20 from https://www.grabon.in/mcaffeine-coupons/ . Use the qualified new-launch shampoo in separate fresh carts. Record the exact coupon response and coupon-specific savings, then reach checkout delivery-address entry. Ask for tester phone or OTP when needed. Do not enter addresses, register, order or pay. Export CSV, screenshots and an evidence-based summary.')}>mCaffeine coupons</button>
    </div>
    <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>The Beardo and mCaffeine examples use qualified product flows without a model key or model calls. They stop at checkout address entry. Other website scenarios use the configured AI model.</p>
    <textarea id="ai-qa-scenario" value={scenario} onChange={e => setScenario(e.target.value)} maxLength={5000} rows={5} disabled={!!active}
      placeholder="Describe the website and the workflow to verify…" style={{ width: '100%', boxSizing: 'border-box', resize: 'vertical', padding: '10px 12px', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--bg-secondary)', color: 'var(--text-primary)', fontSize: 13, lineHeight: 1.5 }} />
    <button className="btn btn-primary" onClick={start} disabled={loading || !!active || !scenario.trim()} style={{ display: 'flex', alignItems: 'center', gap: 7, marginTop: 10 }}>
      {loading || active ? <><LoaderCircle size={14} className="spinner" /> {run?.status === 'needs_input' ? 'Waiting for tester input…' : 'Running scenario…'}</> : <><Play size={14} /> Run AI QA scenario</>}
    </button>
    {error && <div role="alert" style={{ marginTop: 12, padding: '10px 14px', borderRadius: 7, background: 'rgba(224,64,30,0.08)', border: '1px solid var(--feuji-red)', color: 'var(--feuji-red)', fontSize: 12.5, display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
      <span>{error}</span>
      <button
        type="button"
        className="btn btn-sm"
        onClick={() => window.dispatchEvent(new CustomEvent('open-perfsight-settings'))}
        style={{ fontSize: 11.5, background: 'var(--feuji-red)', color: 'white', border: 'none', borderRadius: 6, padding: '4px 10px', cursor: 'pointer', fontWeight: 600 }}
      >
        Open AI Settings
      </button>
    </div>}

    {run?.input_request && <form onSubmit={resume} style={{ marginTop: 16, padding: 14, border: '1px solid var(--feuji-amber)', borderRadius: 8, background: 'rgba(242,141,29,.06)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 700, fontSize: 13 }}><KeyRound size={15} color="var(--feuji-amber)" /> Tester input needed</div>
      <p style={{ margin: '7px 0 12px', color: 'var(--text-muted)', fontSize: 12 }}>{run.input_request.prompt}</p>
      {!run.input_request.manual_handoff && run.input_request.fields.map(field => <label key={field.key} style={{ display: 'block', marginBottom: 9, fontSize: 11.5, fontWeight: 600 }}>
        {field.label}
        <input type={['password', 'email', 'tel'].includes(field.input_type) ? field.input_type : 'text'} inputMode={field.input_type === 'otp' ? 'numeric' : undefined} value={inputValues[field.key] || ''} onChange={e => setInputValues(old => ({ ...old, [field.key]: e.target.value }))} autoComplete="off" required
          style={{ display: 'block', width: '100%', boxSizing: 'border-box', marginTop: 4, padding: '8px 10px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--bg-secondary)', color: 'var(--text-primary)' }} />
      </label>)}
      {run.input_request.manual_handoff && <p style={{ color: 'var(--feuji-red)', fontSize: 12 }}>The current page needs a manual browser step. The agent is running headless and cannot solve visual CAPTCHAs or security challenges; stop this run and complete that step manually.</p>}
      {!run.input_request.manual_handoff && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className="btn btn-primary" type="submit" disabled={loading} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>{loading ? <LoaderCircle size={14} className="spinner" /> : null} Resume run</button>
        {run.input_request.can_resend_otp && <button className="btn btn-ghost" type="button" onClick={resendOTP} disabled={loading}>Resend OTP</button>}
      </div>}
    </form>}

    {run && <div style={{ marginTop: 18 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, padding: 12, borderRadius: 7, border: '1px solid var(--border)', background: 'var(--bg-secondary)', fontSize: 12.5 }}>
        {run.status === 'completed' ? <CheckCircle size={16} color="var(--accent-green)" /> : ['failed', 'blocked', 'cancelled', 'step_limit', 'input_timeout'].includes(run.status) ? <AlertTriangle size={16} color="var(--feuji-red)" /> : <LoaderCircle size={15} className="spinner" />}
        <strong>{run.status.replaceAll('_', ' ')}</strong><span style={{ color: 'var(--text-muted)' }}>· {run.execution_engine === 'supported_store_transactions' ? 'Supported store transaction' : `${run.provider} / ${run.model}`}</span>
      </div>
      {active && <button className="btn btn-ghost" type="button" onClick={quitRun} disabled={loading} style={{ marginTop: 10, color: 'var(--feuji-red)' }}>Quit run</button>}
      {run.result && <p style={{ margin: '10px 0', fontSize: 13, lineHeight: 1.6 }}>{run.result}</p>}
      {run.error && <p role="alert" style={{ color: 'var(--feuji-red)', fontSize: 12.5 }}>{run.error}</p>}
      {run.offer_evidence?.verdict && <div style={{ marginTop: 12, padding: 12, border: '1px solid var(--border)', borderRadius: 7 }}><strong>Coupon verdict: {run.offer_evidence.verdict.status.replaceAll('_', ' ')}</strong><p style={{ fontSize: 12 }}>{run.offer_evidence.verdict.explanation}</p></div>}
      {run.test_plan && <div style={{ marginTop: 10, fontSize: 12, lineHeight: 1.7 }}>
        <strong>Test plan:</strong> {run.test_plan.offer_count} offer(s){run.test_plan.count_assumption ? ' (inferred from your scenario)' : ''} · Stage: {run.workflow_stage} · Up to {run.test_plan.stage_attempt_limit} attempts per stage.
        <div>Authentication: {run.test_plan.authentication}. Stop before payment.</div>
      </div>}
      {run.coupon_audit && run.coupon_audit.row_count > 0 && <div style={{ marginTop: 12, padding: 12, border: '1px solid var(--border)', borderRadius: 6 }}>
        <strong>Coupon audit · {run.coupon_audit.row_count} rows</strong>
        {run.report_urls?.csv ? <a href={artifactUrl(run.report_urls.csv)} style={{ marginLeft: 12 }}>Download CSV</a> : <button onClick={downloadAudit} style={{ marginLeft: 12 }}>Download CSV</button>}
        {run.report_urls?.html && <a href={artifactUrl(run.report_urls.html)} target="_blank" rel="noreferrer" style={{ marginLeft: 12 }}>Open evidence report</a>}
        {run.bundle_url && <a href={new URL(run.bundle_url, 'http://127.0.0.1:8000').href} style={{ marginLeft: 12 }}>Download evidence ZIP</a>}
        <p style={{ fontSize: 12 }}>Review required before submission. Local proof links work only while this project is running.</p>
        {run.coupon_audit.rows.map((row, index) => <div key={index} style={{ marginTop: 10, fontSize: 12 }}>
          <strong>{index + 1}. {row.coupon_code || row.claim} · {row.classification || 'Needs review'}</strong>
          <div>{row.observed_result || row.blocker || 'No merchant result captured'}</div>
          {row.missing.length > 0 && <div style={{ color: 'var(--feuji-red)' }}>Missing: {row.missing.join('; ')}</div>}
        </div>)}
      </div>}
      {run.evidence_summary && <div style={{ marginTop: 12, padding: 12, border: '1px solid var(--border)', borderRadius: 6 }}>
        <strong>Evidence-based AI QA summary</strong>
        <p style={{ fontSize: 12 }}>{run.evidence_summary.explanation}</p>
        <ul style={{ fontSize: 12 }}>{run.evidence_summary.statements.map((statement, index) => <li key={index}>{statement}</li>)}</ul>
      </div>}
      {run.offer_results?.map((offer, index) => <div key={index} style={{ marginTop: 8, padding: 8, border: '1px solid var(--border)', borderRadius: 6, fontSize: 12 }}>
        <strong>Offer {index + 1}: {offer.status}</strong>
        {offer.blocker && <div>{offer.blocker}</div>}
        {offer.offer?.advertised_claim && <div>Advertised: {offer.offer.advertised_claim}</div>}
        {offer.offer?.coupon_code && <div>Code: {offer.offer.coupon_code}</div>}
        {offer.offer?.comparison_status && <div>{offer.offer.comparison_status}</div>}
        <div>Verified: {Object.entries(offer.verification).filter(([, value]) => value).map(([name]) => name.replaceAll('_', ' ')).join(', ') || 'No outcomes verified'}</div>
        <div>{offer.evidence?.map(item => <a key={item.step} href={artifactUrl(item.screenshot)} target="_blank" rel="noreferrer" style={{ marginRight: 10 }}>Step {item.step} evidence</a>)}</div>
      </div>)}
      {run.verification && <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
        {Object.entries(run.verification).filter(([name]) => run.verification_required?.[name] !== false).map(([name, verified]) => <span key={name} className="badge badge-neutral" style={verified ? { color: 'var(--accent-green)', borderColor: 'var(--accent-green)' } : undefined}>
          {verified ? '✓' : '○'} {name.replaceAll('_', ' ')}
        </span>)}
      </div>}
      {run.offer_evidence?.cart_amounts && <div style={{ marginTop: 10, fontSize: 12 }}>
        {run.offer_evidence.before_coupon && <div><strong>Before coupon:</strong> {Object.entries(run.offer_evidence.before_coupon).map(([name, value]) => <span key={name} style={{ marginLeft: 8 }}>{name}: ₹{value.toFixed(2)}</span>)}</div>}
        <strong>Observed cart amounts:</strong> {Object.entries(run.offer_evidence.cart_amounts).map(([name, value]) => <span key={name} style={{ marginLeft: 8 }}>{name}: ₹{value.toFixed(2)}</span>)}
        <div style={{ color: 'var(--text-muted)' }}>Values captured from the cart; this does not establish that a coupon was applied.</div>
      </div>}
      {(run.offer_evidence?.coupon_code || run.offer_evidence?.offer_type === 'automatic') && <div style={{ marginTop: 10, padding: 10, border: '1px solid var(--border)', borderRadius: 7, fontSize: 12, lineHeight: 1.6 }}>
        <strong>Offer mechanism:</strong> {run.offer_evidence.offer_type === 'automatic' ? 'No code required (automatic retailer promotion)' : <code>{run.offer_evidence.coupon_code}</code>}
        {run.offer_evidence.advertised_claim && <div><strong>Advertised:</strong> {run.offer_evidence.advertised_claim}</div>}
        {run.offer_evidence.coupon_result && <div><strong>Retailer result:</strong> {run.offer_evidence.coupon_result}{run.offer_evidence.retailer_result ? ` — ${run.offer_evidence.retailer_result}` : ''}</div>}
        {run.offer_evidence.expected_code_discount && <div><strong>Expected code discount:</strong> {run.offer_evidence.expected_code_discount.kind === 'fixed' ? `₹${run.offer_evidence.expected_code_discount.value}` : `${run.offer_evidence.expected_code_discount.value}%`}</div>}
        {run.offer_evidence.actual_discount && <div><strong>Actual code discount:</strong> {run.offer_evidence.actual_discount.kind === 'fixed' ? `₹${run.offer_evidence.actual_discount.value}` : `${run.offer_evidence.actual_discount.value}%`}</div>}
        {typeof run.offer_evidence.promise_met === 'boolean' && <div><strong>Promised result achieved:</strong> {run.offer_evidence.promise_met ? 'Yes' : 'No'}</div>}
      </div>}
      {run.events.map(event => <div key={event.step} style={{ marginTop: 10, padding: 11, border: '1px solid var(--border)', borderRadius: 7 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 11.5 }}><strong>Step {event.step} · {event.action.replaceAll('_', ' ')}</strong><time style={{ color: 'var(--text-muted)' }}>{new Date(event.at).toLocaleString()}</time></div>
        {event.message && <div style={{ marginTop: 5, fontSize: 12, lineHeight: 1.5 }}>{event.message}</div>}
        {event.title && <div style={{ marginTop: 4, color: 'var(--text-muted)', fontSize: 11.5 }}>{event.title} · {event.url}</div>}
        {event.screenshot && <a href={artifactUrl(event.screenshot)} target="_blank" rel="noreferrer" style={{ display: 'inline-flex', alignItems: 'center', gap: 5, marginTop: 7, color: 'var(--feuji-red)', fontSize: 11.5 }}>Open genuine browser screenshot <ExternalLink size={11} /></a>}
        {event.screenshot && <img src={artifactUrl(event.screenshot)} alt={`Browser evidence for step ${event.step}`} loading="lazy" style={{ display: 'block', maxWidth: '100%', maxHeight: 440, objectFit: 'contain', objectPosition: 'top left', marginTop: 8, border: '1px solid var(--border)', borderRadius: 5 }} />}
        {(event.console_errors?.length || event.page_errors?.length) ? <div style={{ marginTop: 6, color: 'var(--feuji-red)', fontSize: 11 }}>Browser errors: {[...(event.console_errors || []), ...(event.page_errors || [])].join(' · ')}</div> : null}
      </div>)}
      {run.status !== 'needs_input' && <a href={`http://localhost:8000/api/ai-qa/runs/${run.run_id}`} target="_blank" rel="noreferrer" style={{ display: 'inline-flex', gap: 5, alignItems: 'center', marginTop: 10, color: 'var(--feuji-red)', fontSize: 12 }}>Open saved run report <ExternalLink size={11} /></a>}
    </div>}
  </div>;
}
