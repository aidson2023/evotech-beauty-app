import { useEffect, useRef, useState } from 'react'
import { CalendarDays, Check, Clock3, LockKeyhole } from 'lucide-react'
import { api, day, displayDate, money, storage, upload, whatsappUrl } from './data'
import type { Booking, Catalog } from './data'

function bookingWhatsappUrl(whatsapp: string, booking: Booking) {
  const whatsappMessage = [
    'Olá, Josy! Gostaria de confirmar meu agendamento.',
    '',
    'Nome: ' + booking.name,
    'Serviço: ' + booking.serviceName,
    'Data: ' + displayDate(booking.date),
    'Horário: ' + booking.time,
    'Valor: ' + money(booking.price),
    '',
    'Aguardo sua confirmação. Obrigada!',
  ].join('\n')
  return whatsappUrl({ whatsapp, whatsappMessage })
}

export default function BookingFlow({ catalog, initial, online, manual = false, onCreated }: { catalog: Catalog; initial: string; online: boolean; manual?: boolean; onCreated?: () => void }) {
  const [step, setStep] = useState(0)
  const [service, setService] = useState(initial)
  const [professional, setProfessional] = useState('')
  const [date, setDate] = useState(day())
  const [time, setTime] = useState('')
  const [slots, setSlots] = useState<string[] | null>(null)
  const [name, setName] = useState('')
  const [phone, setPhone] = useState('')
  const [notes, setNotes] = useState('')
  const [consent, setConsent] = useState(false)
  const [optionalSignal, setOptionalSignal] = useState(false)
  const [photo, setPhoto] = useState<File>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Booking>()
  const submitting = useRef(false)
  const bookingWhatsapp = manual ? undefined : catalog.settings.bookingWhatsapp
  const whatsapp = bookingWhatsapp && result ? bookingWhatsappUrl(bookingWhatsapp, result) : undefined
  const svc = catalog.services.find(item => item.id === service)
  const pro = catalog.team.find(item => item.id === professional)
  const today = day()
  const max = new Date(Date.parse(today) + 90 * 86400000).toISOString().slice(0, 10)
  useEffect(() => {
    if (!service || !professional || !date || !online) return
    let current = true
    setSlots(null)
    setError('')
    api<string[]>('/slots?' + new URLSearchParams({ service, professional, date }))
      .then(value => { if (current) setSlots(value) })
      .catch((err: Error) => { if (current) { setSlots([]); setError(err.message) } })
    return () => { current = false }
  }, [service, professional, date, online])
  async function submit() {
    if (!online || submitting.current || result) return
    submitting.current = true
    setBusy(true); setError('')
    let whatsappTab: Window | null = null
    if (bookingWhatsapp) {
      // Open during the click to retain user activation. Navigate only after the server saves.
      try {
        whatsappTab = window.open('', '_blank')
        if (whatsappTab) whatsappTab.opener = null
      } catch {
        whatsappTab?.close()
        whatsappTab = null
      }
    }
    let saved = false
    try {
      const booking = await api<Booking>(manual ? '/admin/bookings' : '/bookings', 'POST', { service, professional, date, time, name, phone, notes, consent, optionalSignal })
      saved = true
      if (!manual && booking.token) storage.set('reservations', [...new Set([...storage.get<string[]>('reservations', []), booking.token])])
      setResult(booking)
      onCreated?.()
      if (photo) await upload('/bookings/' + booking.token + '/inspiration', photo).catch(() => setError('Reserva criada. A foto de inspiração não pôde ser enviada.'))
      if (bookingWhatsapp && whatsappTab && !whatsappTab.closed) {
        try {
          whatsappTab.location.replace(bookingWhatsappUrl(bookingWhatsapp, booking))
        } catch {
          whatsappTab.close()
        }
      }
    } catch (err) {
      whatsappTab?.close()
      setError((err as Error).message)
    } finally {
      if (!saved) submitting.current = false
      setBusy(false)
    }
  }
  const ready = [Boolean(svc && pro), Boolean(time && slots?.includes(time)), name.trim().length > 0 && /^\+?[0-9 ()-]{10,22}$/.test(phone) && consent]
  const stages = ['Serviço', 'Horário', 'Seus dados', 'Revisão']
  return <section className={manual ? 'booking' : 'container page booking'}>
    {!manual && <div className="section-heading"><span className="eyebrow">RESERVA ONLINE</span><h1>Agende seu horário</h1><p>{catalog.demo ? 'Experimente uma reserva demonstrativa.' : 'Reserve seu momento de cuidado.'}</p></div>}
    {result ? <div className="panel booking-panel">
      <div className="service-icon"><Check/></div>
      <h2>Solicitação registrada</h2>
      <p>{result.serviceName} · {displayDate(result.date)} às {result.time}</p>
      {error && <p role="alert" className="notice">{error}</p>}
      {whatsapp && <p>Para falar com Josy sobre este agendamento, confirme o envio da mensagem no WhatsApp.</p>}
      {whatsapp && result.status === 'aguardando_sinal' && <p>O agendamento aguarda o sinal. Consulte a reserva para ver as instruções.</p>}
      <p>Guarde o link privado para consultar a situação da reserva.</p>
      {whatsapp ? <div className="form-actions">
        <a className="primary" href={whatsapp}>Abrir WhatsApp</a>
        <a className="secondary" href={'#/perfil?reserva=' + result.token}>Consultar reserva</a>
      </div> : <a className="primary" href={'#/perfil?reserva=' + result.token}>Consultar reserva</a>}
    </div> :
    <>
      <ol className="steps">{stages.map((label, index) => <li key={label} aria-current={index === step ? 'step' : undefined}><span>{index < step ? <Check size={15}/> : index + 1}</span>{label}</li>)}</ol>
      <form className="panel booking-panel" onSubmit={event => { event.preventDefault(); if (step < 3 && ready[step]) { setError(''); setStep(step + 1) } else if (step === 3) void submit() }}>
        <h2>{['Escolha o atendimento', 'Escolha a data e o horário', 'Informe seus dados', 'Confira sua solicitação'][step]}</h2>
        {step === 0 && <>
          <label>Serviço<select aria-label="Serviço" required value={service} onChange={event => { setService(event.target.value); setProfessional(''); setTime('') }}><option value="">Selecione um serviço</option>{catalog.services.map(item => <option key={item.id} value={item.id}>{item.name} · {money(item.price)} · {item.duration} min</option>)}</select></label>
          <label>Profissional<select aria-label="Profissional" required disabled={!service} value={professional} onChange={event => { setProfessional(event.target.value); setTime('') }}><option value="">Selecione uma profissional</option>{catalog.team.filter(person => person.services.includes(service)).map(person => <option key={person.id} value={person.id}>{person.name}</option>)}</select></label>
          {service && !catalog.team.some(person => person.services.includes(service)) && <p>Nenhuma profissional disponível para esse serviço.</p>}
        </>}
        {step === 1 && <>
          <label>Data<input required type="date" min={today} max={max} value={date} onChange={event => { setDate(event.target.value); setTime('') }}/></label>
          {!online ? <p>Conecte-se para consultar os horários.</p> : slots === null ? <p role="status">Consultando horários…</p> : slots.length === 0 ? <p>Sem horários disponíveis nesta data.</p> : <div className="slots" aria-label="Horários disponíveis">{slots.map(slot => <button type="button" aria-pressed={slot === time} className={slot === time ? 'selected' : ''} key={slot} onClick={() => setTime(slot)}>{slot}</button>)}</div>}
        </>}
        {step === 2 && <>
          <label>Nome<input required autoComplete="name" maxLength={100} value={name} onChange={event => setName(event.target.value)}/></label>
          <label>WhatsApp<input required type="tel" autoComplete="tel" minLength={10} maxLength={22} value={phone} onChange={event => setPhone(event.target.value)} placeholder="(00) 00000-0000"/></label>
          <label>Observações (opcional)<textarea maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)}/></label>
          <label>Foto de inspiração (opcional)<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => setPhoto(event.target.files?.[0])}/>{photo && <small>{photo.name}</small>}</label>
          <label className="check"><input type="checkbox" required checked={consent} onChange={event => setConsent(event.target.checked)}/><span>{catalog.demo ? 'Vou usar apenas dados fictícios nesta demonstração.' : 'Autorizo o uso dos dados para gerenciar meu atendimento.'}</span></label>
        </>}
        {step === 3 && <div className="booking-summary">
          <p><b>{svc?.name}</b> com {pro?.name}</p><p><CalendarDays size={18}/>{displayDate(date)} às {time}</p><p><Clock3 size={18}/>{svc?.duration} min · {money(svc?.price || 0)}</p>
          <p>{name} · {phone}</p>{notes && <p>{notes}</p>}{photo && <p>Foto de inspiração · {photo.name}</p>}
          <p><LockKeyhole size={17}/>{catalog.settings.cancelPolicy}</p>
          {!catalog.settings.deposit.required && catalog.settings.deposit.optional && <label className="check"><input type="checkbox" checked={optionalSignal} onChange={event => setOptionalSignal(event.target.checked)}/>Enviar sinal {catalog.demo ? 'simulado' : 'por Pix'}</label>}
          {catalog.settings.deposit.required && <p>{catalog.demo ? 'O sinal será simulado.' : 'A reserva exige sinal. Os dados do Pix serão exibidos no link privado.'}</p>}
        </div>}
        {error && <p className="notice" role="alert">{error}</p>}
        <div className="form-actions">{step > 0 && <button className="secondary" type="button" disabled={busy} onClick={() => { setError(''); setStep(step - 1) }}>Voltar</button>}<button className="primary" type="submit" disabled={busy || !online || (step < 3 && !ready[step])}>{step === 3 ? busy ? 'Enviando…' : 'Confirmar solicitação' : 'Continuar'}</button></div>
      </form>
    </>}
  </section>
}
