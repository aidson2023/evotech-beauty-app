import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { CalendarDays, Download, LockKeyhole } from 'lucide-react'
import { api, displayDate, labels, money, promptInstall, storage, upload } from './data'
import type { Booking, Catalog } from './data'

export default function Profile({ catalog, initial, children }: { catalog: Catalog; initial: string; children: ReactNode }) {
  const [token, setToken] = useState(initial)
  const [query, setQuery] = useState(initial)
  const [records, setRecords] = useState<{token: string; booking: Booking}[]>([])
  const [selected, setSelected] = useState<Booking>()
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [preference, setPreference] = useState('')
  const [busy, setBusy] = useState(false)
  const [showInstall, setShowInstall] = useState(false)
  useEffect(() => {
    let current = true
    Promise.allSettled(storage.get<string[]>('reservations', []).map(async t => ({token:t, booking: await api<Booking>('/bookings/' + encodeURIComponent(t))}))).then(results => {
      if (current) setRecords(results.flatMap(result => result.status === 'fulfilled' ? [result.value] : []))
    })
    return () => { current = false }
  }, [selected])
  useEffect(() => {
    if (!token) return
    let current = true
    setBusy(true); setError(''); setSelected(undefined)
    api<Booking>('/bookings/' + encodeURIComponent(token)).then(value => { if (current) setSelected(value) })
      .catch((err: Error) => { if (current) setError(err.message) }).finally(() => { if (current) setBusy(false) })
    return () => { current = false }
  }, [token])
  async function action(kind: string, file?: File) {
    setBusy(true); setError(''); setFeedback('')
    try {
      if (file) await upload('/bookings/' + token + '/' + kind, file)
      else await api('/bookings/' + token + '/' + kind, 'POST', kind === 'reschedule' ? {preference} : undefined)
      setSelected(await api<Booking>('/bookings/' + token))
      setFeedback(kind === 'reschedule' ? 'Preferência enviada à administração.' : kind === 'proof' ? 'Comprovante enviado para análise.' : 'Reserva cancelada.')
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  function consult(input: string) {
    const text = input.trim()
    const match = text.match(/[?&]reserva=([A-Za-z0-9_-]+)/)
    setToken(match?.[1] || text); setFeedback('')
  }
  return <section className="container page"><div className="section-heading"><span className="eyebrow">MINHA ÁREA</span><h1>Meu perfil</h1><p>Consulte reservas e reúna suas inspirações.</p></div>
    <div className="profile-grid">
      <div className="panel"><div className="service-icon"><CalendarDays/></div><h2>Minhas reservas</h2>{records.length ? <ul className="record-list">{records.map(({token: id, booking}) => <li key={id}><button type="button" onClick={() => consult(id)}>{booking.serviceName} · {displayDate(booking.date)}<small>{labels[booking.status]}</small></button></li>)}</ul> : <p>As reservas criadas neste dispositivo aparecem aqui.</p>}
        <form onSubmit={event => { event.preventDefault(); consult(query) }}><label>Link ou código privado<input value={query} onChange={event => setQuery(event.target.value)} required/></label><button className="secondary">Consultar reserva</button></form>
      </div>
      <div className="panel"><div className="service-icon"><Download/></div><h2>Instalar aplicativo</h2><p>Adicione um atalho à tela inicial.</p><button className="secondary" onClick={async () => { if (!await promptInstall()) setShowInstall(!showInstall) }}>Instalar ou ver instruções</button>
      {showInstall && <p>No Android, abra o menu do navegador e selecione “Instalar aplicativo”. No iPhone, use Safari, toque em Compartilhar e selecione “Adicionar à Tela de Início”.</p>}
      {catalog.settings.whatsapp && <p><a href={'https://wa.me/' + catalog.settings.whatsapp}>Falar pelo WhatsApp</a></p>}</div>
    </div>
    {busy && <p role="status">Carregando…</p>}{error && <p role="alert" className="notice">{error}</p>}{feedback && <p role="status" className="notice">{feedback}</p>}
    {selected && <article className="panel reservation"><h2>{selected.serviceName}</h2><p>{displayDate(selected.date)} às {selected.time} · {selected.professionalName}</p><strong className="status">{labels[selected.status]}</strong>
      <p><LockKeyhole size={17}/> Link privado. Compartilhe apenas com pessoas de confiança.</p>
      <label>Link da reserva<input readOnly value={location.origin + '/#/perfil?reserva=' + token} onFocus={event => event.target.select()}/></label>
      {selected.status === 'aguardando_sinal' && <div><p>Sinal {catalog.demo ? 'demonstrativo' : ''} · {money(selected.signal)}</p>{selected.expires && <p>Até {new Date(selected.expires * 1000).toLocaleString('pt-BR', {timeZone:'America/Sao_Paulo'})}</p>}{selected.pix && <p>Chave Pix: {selected.pix}</p>}<p>{selected.instructions}</p><label>Enviar imagem do comprovante<input disabled={busy} type="file" accept="image/jpeg,image/png,image/webp" onChange={event => { const file = event.target.files?.[0]; if (file) void action('proof', file) }}/></label></div>}
      {['pendente','confirmado','aguardando_sinal','em_analise'].includes(selected.status) && <><p>{catalog.settings.cancelPolicy}</p><form onSubmit={event => { event.preventDefault(); void action('reschedule') }}><label>Preferência para reagendamento<input required maxLength={100} value={preference} onChange={event => setPreference(event.target.value)}/></label><div className="form-actions"><button className="secondary" disabled={busy}>Solicitar reagendamento</button><button type="button" className="secondary danger" disabled={busy} onClick={() => { if (window.confirm('Cancelar esta reserva?')) void action('cancel') }}>Cancelar reserva</button></div></form></>}
    </article>}
    <div className="favorites"><h2>Fotos favoritas</h2>{children}</div>
  </section>
}
