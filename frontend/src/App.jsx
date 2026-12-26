import React, { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import Icon from './Icons'
import { request, streamChat } from './api'
import { CartPanel, OrderTracker, ToolTrace } from './Panels'

const suggestions = ['Find spicy vegetarian food under ₹300', 'Show me the best rated restaurants', 'Help me build a lunch order']
const newId = () => crypto.randomUUID()
export default function App() {
  const [conversation, setConversation] = useState(newId)
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [traces, setTraces] = useState([])
  const [cart, setCart] = useState(null)
  const [order, setOrder] = useState(null)
  const [clearing, setClearing] = useState(false)
  const [cartError, setCartError] = useState('')

  const bottom = useRef(null)
  const input = useRef(null)
  useEffect(() => {
    let active = true
    const refresh = async () => {
      try { const data = await request('/api/cart'); if (active) setCart(data) } catch {}
    }
    refresh()
    const timer = setInterval(refresh, 5000)
    return () => { active = false; clearInterval(timer) }
  }, [])
  useEffect(() => {
    if (!order?.id) return
    const refresh = async () => {
      try { setOrder(await request('/api/orders/' + order.id)) } catch {}
    }
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [order?.id])
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages, busy])
  async function send(value) {
    const text = value.trim()
    if (!text || busy) return
    setDraft(''); setBusy(true)
    setMessages(old => [...old, { role: 'user', text }, { role: 'assistant', text: '' }])
    const append = part => setMessages(old => old.map((m, i) => i === old.length - 1 ? { ...m, text: m.text + part } : m))

    try {
      await streamChat(conversation, text, e => {
        if (e.type === 'text') append(e.text)
        if (e.type === 'error') append(String.fromCharCode(10) + e.message)
        if (e.type === 'tool_start') {

          const id = crypto.randomUUID()

          setTraces(old => [...old, { id, name: e.name, args: e.arguments }])

        }
        if (e.type === 'tool_result') setTraces(old => {
          const i = old.findLastIndex(t => t.name === e.name && t.result === undefined)
          return old.map((t, j) => j === i ? { ...t, result: e.result } : t)
        })
        if (e.type === 'cart') setCart(e.cart)
        if (e.type === 'order') setOrder(e.order)
      })
    } catch (err) { append(String.fromCharCode(10) + err.message) }
    finally { setBusy(false); input.current?.focus() }
  }
  async function clearCart() {
    setClearing(true); setCartError('')
    try { setCart(await request('/api/cart', { method: 'DELETE' })) }
    catch (err) { setCartError('Could not clear the cart (' + err.message + '). Please try again.') }
    finally { setClearing(false) }
  }
  function reset() {
    setConversation(newId()); setMessages([]); setTraces([]); setDraft('')
  }
  return <div className="shell">
    <header className="topbar">
      <div className="brand"><div className="brand-mark"><Icon name="bowl" size={26}/></div><div><strong>Twiggy <span>Genie</span></strong><small>FOOD ASSISTANT</small></div></div>
      <div className="location"><Icon name="pin" size={16}/> Bengaluru</div>
    </header>
    <main className="workspace">
      <section className="chat-card">
        <div className="card-head"><div className="head-title"><span className="head-icon"><Icon name="spark" size={19}/></span><div><h1>Genie chat</h1><p>Your conversational ordering desk</p></div></div>
          <button className="reset" onClick={reset} disabled={busy}><Icon name="reset" size={15}/> New chat</button>
        </div>
        <div className="messages">
          {messages.length === 0 ? <div className="welcome">
            <div className="welcome-icon"><Icon name="spark" size={31}/></div>
            <div className="eyebrow">YOUR FOOD ASSISTANT</div>
            <h2>What are you craving?</h2>
            <p>Explore menus, build your cart and place an order with Genie.</p>
            <div className="suggestions">{suggestions.map(s => <button key={s} onClick={() => send(s)}><span>{s}</span><Icon name="chevron" size={16}/></button>)}</div>
          </div> : messages.map((m, i) => <div key={i} className={'message ' + m.role}>
            <div className="message-label">{m.role === 'assistant' ? <><Icon name="spark" size={15}/> Genie</> : 'You'}</div>
            {m.role === 'assistant' ?
              <div className="bubble markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}>{m.text || (busy && i === messages.length - 1 ? 'Thinking…' : '')}</ReactMarkdown></div>
              : <div className="bubble">{m.text}</div>}
          </div>)}
          <div ref={bottom}/>
        </div>
        <form className="composer" onSubmit={e => { e.preventDefault(); send(draft) }}>
          <div className="input-wrap"><textarea ref={input} value={draft} onChange={e => setDraft(e.target.value)} rows={1} placeholder="Ask Genie about food or your order…" onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(draft) } }}/>
            <button className="send" disabled={busy || !draft.trim()} aria-label="Send message"><Icon name="send" size={19}/></button></div>
          <p>Enter to send · Shift + Enter for a new line</p>
        </form>
      </section>
      <aside className="side">
        <div className="side-card"><ToolTrace traces={traces}/></div>
        <div className="side-card"><CartPanel cart={cart} onClear={clearCart} clearing={clearing || busy} error={cartError}/></div>
        <OrderTracker order={order}/>
      </aside>
    </main>
    <footer>Twiggy Genie <span>·</span> Local demo workspace</footer>
  </div>
}
