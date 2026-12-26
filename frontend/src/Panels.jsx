import React from 'react'
import Icon from './Icons'
const money = p => '₹' + (p / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })
export function ToolTrace({ traces }) {
  return <div className="panel-body"><div className="panel-heading"><h2>Tool activity</h2><span className="pill">{traces.length} calls</span></div>
    <p className="muted">Inspect the tools Genie uses during this chat.</p>
    {!traces.length ? <div className="empty"><div className="empty-icon"><Icon name="trace" size={24}/></div><strong>No tool calls yet</strong><span>Calls and results will appear here as Genie works.</span></div>
      : <div className="trace-list">{traces.map((t, i) => <details key={t.id} className="trace-item" open={i === traces.length - 1}>
        <summary><span className="trace-number">{String(i + 1).padStart(2, '0')}</span><b>{t.name}</b><span className="trace-state">{t.result === undefined ? 'Running' : 'Done'}</span></summary>
        <div className="trace-detail"><label>Arguments</label><pre>{JSON.stringify(t.args, null, 2)}</pre><label>Result</label><pre>{t.result === undefined ? 'Waiting…' : JSON.stringify(t.result, null, 2)}</pre></div>
      </details>)}</div>}
  </div>
}
export function CartPanel({ cart, onClear, clearing, error }) {
  return <div className="panel-body"><div className="panel-heading"><h2>Live cart</h2>
    <button className="clear-cart" onClick={onClear} disabled={clearing || !cart?.items?.length}>Clear</button></div>
    {error && <p className="cart-error" role="alert">{error}</p>}
    {!cart?.items?.length ? <div className="empty"><div className="empty-icon"><Icon name="cart" size={24}/></div><strong>Your cart is empty</strong><span>Ask Genie to add a dish to get started.</span></div> :
      <><div className="cart-list">{cart.items.map(i => <div className="cart-item" key={i.id}><span><b>{i.name}</b><small>Qty {i.quantity}</small></span><strong>{money(i.price_paise * i.quantity)}</strong></div>)}</div>
      <div className="total"><span>Total</span><b>{money(cart.total_paise)}</b></div></>}
  </div>
}
const stages = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
export function OrderTracker({ order }) {
  const index = stages.indexOf(order?.status)
  return <section className="side-card tracker"><div className="tracker-title"><span className="head-icon"><Icon name="box" size={18}/></span><div><h2>Order tracker</h2><p>{order ? 'Order #' + order.id : 'Live delivery updates'}</p></div></div>
    {!order ? <div className="tracker-empty"><Icon name="clock" size={16}/> No active order</div> :
      <><div className="progress">{stages.map((s, i) => <span key={s} className={i <= index ? 'filled' : ''}/>)}</div>
      <div className="order-meta"><b>{order.status.replaceAll('_', ' ')}</b><span>{order.eta_minutes} min ETA</span></div></>}
  </section>
}
