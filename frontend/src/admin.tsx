import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { CalendarDays, ChartNoAxesCombined, Flower2, Images, LayoutDashboard, LogOut, Palette, Settings2, Sparkles, Tag, Users } from 'lucide-react'
import BookingFlow from './booking'
import { api, day, displayDate, imageUrl, labels, money, upload } from './data'
import type { Booking, Catalog, Settings } from './data'

const panes = [
  ['dashboard','Visão geral',LayoutDashboard], ['agenda','Agenda',CalendarDays], ['team','Profissionais',Users],
  ['clients','Clientes',Users], ['services','Serviços',Sparkles], ['expenses','Financeiro',ChartNoAxesCombined],
  ['gallery','Galeria',Images], ['promotions','Promoções',Tag], ['settings','Personalização',Palette], ['account','Conta',Settings2],
] as const
const stringFields = {name:'Nome do estabelecimento', title:'Título principal', subtitle:'Subtítulo', bookLabel:'Botão de agendamento',
  galleryLabel:'Botão da galeria', about:'Apresentação', address:'Endereço', hours:'Horários', whatsapp:'WhatsApp com código do país',
  instagram:'Usuário do Instagram', footer:'Rodapé', cancelPolicy:'Política de cancelamento'} as const
const assetFields = {cover:'Foto de capa', logo:'Marca visual', icon:'Ícone do aplicativo'} as const
const sectionNames: Record<string, string> = {services:'Serviços',gallery:'Galeria',team:'Equipe',promotions:'Promoções',contact:'Apresentação e localização'}
const colorNames: Record<string,string> = {nude:'Nude',bg:'Fundo',rose:'Rosé',gold:'Dourado',berry:'Destaque e botões',ink:'Texto',white:'Cartões'}
type Value = string | number | boolean | string[] | number[]
type Item = Record<string, Value>
type Field = [string, string, string, Value]
const fields: Record<string, Field[]> = {
  services: [['name','Nome','text',''],['category','Categoria','text',''],['description','Descrição','textarea',''],['price','Preço em centavos','number',3500],['duration','Duração em minutos','number',30],['photo','Foto','image',''],['active','Ativo','checkbox',true]],
  team: [['name','Nome','text',''],['description','Especialidades','textarea',''],['services','Serviços realizados','services',[]],['days','Dias de atendimento','days',[0,1,2,3,4,5]],['start','Início','time','09:00'],['end','Fim','time','18:00'],['breakStart','Início do intervalo','time','12:00'],['breakEnd','Fim do intervalo','time','13:00'],['buffer','Intervalo entre serviços em minutos','number',0],['photo','Foto','image',''],['active','Ativa','checkbox',true]],
  gallery: [['name','Título','text',''],['category','Categoria','text',''],['photo','Foto','image',''],['order','Ordem','number',0],['featured','Destaque','checkbox',false],['active','Ativa','checkbox',true]],
  promotions: [['name','Nome','text',''],['description','Descrição','textarea',''],['discount','Desconto percentual','number',10],['until','Validade','date',''],['active','Ativa','checkbox',true]],
  clients: [['name','Nome','text',''],['phone','WhatsApp somente com números','tel',''],['notes','Observações','textarea','']],
  expenses: [['name','Descrição','text',''],['amount','Valor em centavos','number',0],['date','Data','date','']],
}
type Report = { today: number; counts: Record<string, number>; income: number; expenses: number; profit: number; signals: number; pending: number; byDay: Record<string,number>; byProfessional: Record<string,number> }
type Run = (job: () => Promise<unknown>, message?: string) => Promise<void>
const initialRange = () => ({start: day().slice(0, 8) + '01', end: day()})
const plusDays = (value: string, count: number) => new Date(Date.parse(value) + count * 86400000).toISOString().slice(0, 10)

function AssetInput({ label, value, change, run }: { label: string; value: string; change: (value: string) => void; run: Run }) {
  return <div className="asset-field"><label>{label}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => { const file = event.target.files?.[0]; if (file) void run(async () => change((await upload<{url:string}>('/admin/media', file)).url), 'Imagem carregada. Salve para aplicar.') }}/></label>{value && <div><img src={imageUrl(value, true)} alt="Prévia" loading="lazy" decoding="async"/><button type="button" className="secondary" onClick={() => change('')}>Remover imagem</button></div>}</div>
}
function Customize({ value, setValue, run, onSave }: { value: Settings; setValue: (value: Settings) => void; run: Run; onSave: () => void }) {
  const [preview, setPreview] = useState(true)
  function move(section: string, offset: number) {
    const sections = [...value.sections]
    const index = sections.indexOf(section)
    ;[sections[index], sections[index + offset]] = [sections[index + offset], sections[index]]
    setValue({...value, sections})
  }
  return <form className="customize" onSubmit={event => { event.preventDefault(); void run(async () => { setValue(await api('/admin/settings', 'PUT', value)); onSave() }, 'Personalização salva.') }}>
    <div className="panel admin-fields">
      <h2>Identidade e conteúdo</h2>
      {Object.entries(stringFields).map(([key, label]) => <label key={key}>{label}<input value={value[key as keyof typeof stringFields]} onChange={event => setValue({...value, [key]:event.target.value})}/></label>)}
      {Object.entries(assetFields).map(([key, label]) => <AssetInput key={key} label={label} value={value[key as keyof typeof assetFields]} change={url => setValue({...value, [key]:url})} run={run}/>)}
      <h2>Títulos das seções</h2>
      {Object.entries(sectionNames).map(([section, name]) => <label key={section}>Título · {name}<input required maxLength={100} value={value.sectionTitles[section]} onChange={event => setValue({...value, sectionTitles:{...value.sectionTitles,[section]:event.target.value}})}/></label>)}
      <h2>Cores</h2><div className="color-grid">{Object.entries(value.colors).map(([key, color]) => <label key={key}>{colorNames[key]}<input type="color" value={color} onChange={event => setValue({...value, colors:{...value.colors, [key]:event.target.value}})}/></label>)}</div>
      <h2>Seções da página inicial</h2>
      <ol className="section-order">{value.sections.map((section, index) => <li key={section}>{sectionNames[section]} <button type="button" disabled={index === 0} onClick={() => move(section,-1)} aria-label={'Subir ' + sectionNames[section]}>↑</button> <button type="button" disabled={index === value.sections.length - 1} onClick={() => move(section,1)} aria-label={'Descer ' + sectionNames[section]}>↓</button> <button type="button" onClick={() => setValue({...value, sections:value.sections.filter(item => item !== section)})}>Ocultar</button></li>)}</ol>
      {Object.keys(sectionNames).filter(section => !value.sections.includes(section)).map(section => <button key={section} type="button" className="secondary" onClick={() => setValue({...value, sections:[...value.sections,section]})}>Exibir {sectionNames[section]}</button>)}
      <h2>Políticas e sinal</h2>
      <label>Antecedência mínima para alterações (horas)<input type="number" min="0" value={value.cancelHours} onChange={event => setValue({...value, cancelHours:Number(event.target.value)})}/></label>
      <label className="check"><input type="checkbox" checked={value.deposit.required} onChange={event => setValue({...value, deposit:{...value.deposit, required:event.target.checked}})}/> Exigir sinal</label>
      {!value.deposit.required && <label className="check"><input type="checkbox" checked={value.deposit.optional} onChange={event => setValue({...value, deposit:{...value.deposit, optional:event.target.checked}})}/> Oferecer sinal opcional</label>}
      <label>Tipo do sinal<select value={value.deposit.kind} onChange={event => setValue({...value, deposit:{...value.deposit, kind:event.target.value}})}><option value="percent">Porcentagem</option><option value="fixed">Valor em centavos</option></select></label>
      <label>Valor<input type="number" min="1" value={value.deposit.value} onChange={event => setValue({...value, deposit:{...value.deposit, value:Number(event.target.value)}})}/></label>
      <label>Prazo em minutos<input type="number" min="5" value={value.deposit.minutes} onChange={event => setValue({...value, deposit:{...value.deposit, minutes:Number(event.target.value)}})}/></label>
      <label>Chave Pix (produção)<input value={value.deposit.pix} onChange={event => setValue({...value, deposit:{...value.deposit, pix:event.target.value}})}/></label>
      <label>Instruções de pagamento<textarea value={value.deposit.instructions} onChange={event => setValue({...value, deposit:{...value.deposit, instructions:event.target.value}})}/></label>
      <div className="form-actions"><button className="primary">Salvar personalização</button><button type="button" className="secondary" onClick={() => { if (window.confirm('Restaurar as configurações visuais?')) void run(async () => { setValue(await api('/admin/settings/reset','POST')); onSave() },'Identidade visual restaurada.') }}>Restaurar visual</button></div>
    </div>
    <aside className="preview"><button type="button" className="secondary" aria-expanded={preview} onClick={() => setPreview(!preview)}>{preview ? 'Ocultar prévia' : 'Mostrar prévia'}</button>{preview && <div className="preview-card" style={{background:value.colors.bg,color:value.colors.ink,borderColor:value.colors.nude}}>{value.cover && <img src={imageUrl(value.cover, true)} alt="Capa" decoding="async"/>}<div>{value.logo && <img className="preview-logo" src={value.logo} alt="Marca"/>}<small>{value.name}</small><h2>{value.title}</h2><p>{value.subtitle}</p><span style={{background:value.colors.berry,color:"#fff"}}>{value.bookLabel}</span><p>{value.galleryLabel}</p><ol>{value.sections.map(section => <li key={section}>{value.sectionTitles[section]}</li>)}</ol><small>{value.footer}</small></div></div>}</aside>
  </form>
}
function Editor({ kind, rows, catalog, run, refresh }: { kind: string; rows: Item[]; catalog?: Catalog; run: Run; refresh: () => Promise<void> }) {
  const [id, setId] = useState('')
  const [draft, setDraft] = useState<Item>()
  const fieldsForKind = fields[kind]
  function open(row?: Item) {
    setId(row ? String(row.id) : crypto.randomUUID())
    setDraft(Object.fromEntries(fieldsForKind.map(([key,,type, fallback]) => [key, row?.[key] ?? (type === 'date' ? day() : fallback)])))
  }
  return <div className="panel"><div className="row-heading"><h2>{kind === 'expenses' ? 'Despesas' : 'Cadastros'}</h2><button className="secondary" onClick={() => open()}>Adicionar</button></div>
    {rows.length ? <ul className="record-list">{rows.map(row => <li key={String(row.id)}><button onClick={() => open(row)}>{row.name}{row.active === false && ' · Inativo'}{kind === 'expenses' && <small>{displayDate(String(row.date))} · {money(Number(row.amount))}</small>}</button></li>)}</ul> : <p>Nenhum registro cadastrado.</p>}
    {draft && <form className="editor" onSubmit={event => { event.preventDefault(); void run(async () => { await api('/admin/catalog/' + kind + '/' + id, 'PUT', draft); await refresh(); setDraft(undefined) }, 'Cadastro salvo.') }}>
      <h3>{rows.some(row => row.id === id) ? 'Editar cadastro' : 'Novo cadastro'}</h3>
      {fieldsForKind.map(([key,label,type]) => {
        const change = (value: Value) => setDraft({...draft,[key]:value})
        const value = draft[key]
        if (type === 'image') return <AssetInput key={key} label={label} value={String(value)} change={change} run={run}/>
        if (type === 'checkbox') return <label className="check" key={key}><input type="checkbox" checked={Boolean(value)} onChange={event => change(event.target.checked)}/>{label}</label>
        if (type === 'days' || type === 'services') {
          const options = type === 'days' ? ['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'].map((name,index) => ({name,id:index})) : catalog?.services || []
          return <fieldset key={key}><legend>{label}</legend>{options.map(option => <label key={option.id} className="check"><input type="checkbox" checked={(value as Value[]).includes(option.id)} onChange={event => {
            const list = value as (string|number)[]
            const next = event.target.checked ? [...list, option.id] : list.filter(item => item !== option.id)
            change(type === 'days' ? next as number[] : next as string[])
          }}/>{option.name}</label>)}</fieldset>
        }
        return <label key={key}>{label}{type === 'textarea' ? <textarea value={String(value)} onChange={event => change(event.target.value)}/> : <input required type={type} value={String(value)} onChange={event => change(type === 'number' ? Number(event.target.value) : event.target.value)}/>}</label>
      })}
      <div className="form-actions"><button className="primary">Salvar</button><button type="button" className="secondary" onClick={() => setDraft(undefined)}>Fechar</button>{kind === 'clients' && rows.some(row => row.id === id) && <button type="button" className="secondary danger" onClick={() => { if (window.confirm('Excluir dados e anonimizar todas as reservas deste contato?')) void run(async () => { await api('/admin/clients/' + rows.find(row => row.id === id)?.phone,'DELETE'); await refresh(); setDraft(undefined) },'Dados pessoais removidos.') }}>Excluir dados</button>}{kind === 'gallery' && rows.some(row => row.id === id) && <button type="button" className="secondary danger" onClick={() => { if (window.confirm('Excluir a entrada da galeria?')) void run(async () => { await api('/admin/catalog/gallery/' + id,'DELETE'); await refresh(); setDraft(undefined) },'Entrada excluída.') }}>Excluir</button>}</div>
    </form>}
  </div>
}

function RescheduleForm({ row, catalog, run, refresh, busy }: {
  row: Booking; catalog: Catalog; run: Run; refresh: () => Promise<void>; busy: boolean
}) {
  const [open, setOpen] = useState(false)
  const [date, setDate] = useState(row.date < day() ? day() : row.date)
  const [professional, setProfessional] = useState(row.professional)
  const [time, setTime] = useState('')
  const [slots, setSlots] = useState<string[]>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const path = '/admin/bookings/' + [row.professional, row.date, row.id, 'move'].join('/')
  const team = catalog.team.filter(person => person.services.includes(row.service || ''))
  useEffect(() => {
    if (!open || !date || !professional) return
    let current = true
    setSlots(undefined); setTime(''); setError('')
    const params = new URLSearchParams({target_date: date, target_professional: professional})
    api<string[]>(path + '?' + params).then(options => {
      if (current) setSlots(options)
    }).catch((err: Error) => {
      if (current) { setSlots([]); setError(err.message) }
    })
    return () => { current = false }
  }, [open, date, professional, path, revision])
  if (!open) return <button type="button" className="secondary" onClick={() => setOpen(true)}>Reagendar</button>
  return <form className="reschedule-form" onSubmit={event => {
    event.preventDefault()
    void run(async () => {
      try { await api(path, 'POST', {date, professional, time}) }
      catch (err) { setRevision(value => value + 1); throw err }
      setOpen(false)
      await refresh()
    }, 'Reserva reagendada. O link de consulta continua válido.')
  }}>
    <label>Nova profissional<select aria-label="Nova profissional" required value={professional} onChange={event => {
      setTime(''); setProfessional(event.target.value)
    }}>
      <option value="">Selecione</option>
      {!team.some(person => person.id === row.professional) && <option value={row.professional} disabled>{row.professionalName}</option>}
      {team.map(person => <option key={person.id} value={person.id}>{person.name}</option>)}
    </select></label>
    <label>Nova data<input type="date" required min={day()} max={plusDays(day(),90)} value={date} onChange={event => {
      setTime(''); setDate(event.target.value)
    }}/></label>
    <label>Novo horário<select aria-label="Novo horário" required value={time} disabled={!slots?.length} onChange={event => setTime(event.target.value)}>
      <option value="">Selecione</option>
      {slots?.map(slot => <option key={slot}>{slot}</option>)}
    </select></label>
    {error && <p className="notice" role="alert">{error}</p>}
    {!error && date && professional && <small role="status">{!slots ? 'Consultando disponibilidade…' : slots.length === 0 ? 'Nenhum horário disponível.' : ''}</small>}
    <div className="form-actions"><button className="primary" disabled={busy || !slots?.includes(time)}>Confirmar reagendamento</button>
      <button type="button" className="secondary" disabled={busy} onClick={() => setOpen(false)}>Fechar</button></div>
  </form>
}

export default function Admin({ catalog, onSave }: { catalog?: Catalog; onSave: () => void }) {
  const recoveryToken = new URLSearchParams(location.hash.split('?')[1]).get('recuperar')
  const [recovering, setRecovering] = useState(false)
  const [authenticated, setAuthenticated] = useState(false)
  const [checking, setChecking] = useState(true)
  const [pane, setPane] = useState('dashboard')
  const [config, setConfig] = useState<Settings>()
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [range, setRange] = useState(initialRange)
  const [professional, setProfessional] = useState('')
  const [report, setReport] = useState<Report>()
  const [records, setRecords] = useState<Booking[]>([])
  const [rows, setRows] = useState<Item[]>([])
  const [page, setPage] = useState(0)
  const [total, setTotal] = useState(0)
  const [manual, setManual] = useState(false)
  const [block, setBlock] = useState(false)
  const query = new URLSearchParams({...range, ...(professional && pane !== 'clients' ? {professional} : {})})
  useEffect(() => {
    api<Settings>('/admin/settings').then(data => { setAuthenticated(true); setConfig(data) }).catch(() => undefined).finally(() => setChecking(false))
  }, [])
  async function refresh(isCurrent = () => true) {
    if (fields[pane]) {
      const data = await api<Item[]>('/admin/catalog/' + pane + '?page=' + page)
      if (isCurrent()) setRows(data)
    }
    if (!range.start || !range.end) return
    if (pane === 'dashboard' || pane === 'expenses') {
      const data = await api<Report>('/admin/reports?' + query)
      if (isCurrent()) setReport(data)
    }
    if (pane === 'agenda' || pane === 'clients') {
      const response = await api<{items: Booking[]; total: number}>('/admin/bookings?' + query + '&page=' + page)
      if (isCurrent()) { setRecords(response.items); setTotal(response.total) }
    }
  }
  useEffect(() => {
    let current = true
    if (authenticated) void refresh(() => current).catch((err: Error) => { if (current) setError(err.message) })
    return () => { current = false }
  }, [authenticated, pane, range.start, range.end, professional, page])
  function updateRange(bound: 'start' | 'end', value: string) {
    setPage(0); setError('')
    setRange(current => {
      const next = {...current, [bound]:value}
      if (next.start && next.end && next.start > next.end) next[bound === 'start' ? 'end' : 'start'] = value
      return next
    })
  }
  const run: Run = async (job, feedback) => {
    if (busy) return
    setBusy(true); setMessage(''); setError('')
    try { await job(); if (feedback) setMessage(feedback) }
    catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  function selectPane(name: string) {
    if (name === pane) return
    setPane(name); setPage(0); setRows([]); setRecords([]); setReport(undefined); setError(''); setMessage('')
  }
  function credentials(event: FormEvent<HTMLFormElement>, change = false) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    void run(async () => {
      if (change) { await api('/admin/account','PUT',data); setAuthenticated(false) }
      else { await api('/admin/login','POST',data); setConfig(await api('/admin/settings')); setAuthenticated(true) }
    }, change ? 'Conta atualizada. Entre com as novas credenciais.' : undefined)
  }
  function recover(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = Object.fromEntries(new FormData(event.currentTarget))
    void run(async () => {
      if (recoveryToken) {
        await api('/admin/recovery/confirm','POST',{...data,token:recoveryToken})
        location.hash = '/admin'
      } else {
        await api('/admin/recovery','POST',data)
        setRecovering(false)
      }
    }, recoveryToken ? 'Senha alterada. Entre com a nova senha.' : 'Se houver uma conta com este e-mail, você receberá o link.')
  }
  if (!authenticated && (recovering || recoveryToken)) return <main className="admin-login"><form className="panel" onSubmit={recover}><h1>Recuperação de acesso</h1>{recoveryToken ? <label>Nova senha<input name="password" type="password" autoComplete="new-password" minLength={14} required/></label> : <label>E-mail<input name="email" type="email" required/></label>}{error && <p className="notice" role="alert">{error}</p>}<div className="form-actions"><button className="primary" disabled={busy}>{recoveryToken ? 'Alterar senha' : 'Enviar link'}</button><button className="secondary" type="button" onClick={() => { location.hash = '/admin'; setRecovering(false); setError('') }}>Voltar</button></div></form></main>
  if (!authenticated) return <main className="admin-login"><a href="#/" className="back-link">Voltar à esmalteria</a><form className="panel" onSubmit={credentialsEvent => credentials(credentialsEvent)}><div className="service-icon"><Flower2/></div><h1>Painel administrativo</h1>{checking ? <p role="status">Verificando sessão…</p> : <><label>E-mail<input name="email" type="email" required autoComplete="username"/></label><label>Senha<input name="password" type="password" required autoComplete="current-password"/></label><button className="primary" disabled={busy}>{busy ? 'Entrando…' : 'Entrar'}</button>{catalog?.recovery && <p><button type="button" className="secondary" onClick={() => setRecovering(true)}>Esqueci minha senha</button></p>}</>}{error && <p className="notice" role="alert">{error}</p>}{message && <p role="status">{message}</p>}</form></main>
  return <div className="admin-shell" aria-busy={busy}>
    <aside className="admin-sidebar"><a className="brand" href="#/"><span className="brand-icon"><Flower2 size={23}/></span><span><strong>{config?.name}</strong><small>ADMINISTRAÇÃO</small></span></a>
      <nav aria-label="Painel">{panes.map(([id,name,Icon]) => <button key={id} aria-current={pane === id ? 'page' : undefined} onClick={() => selectPane(id)}><Icon size={18}/>{name}</button>)}</nav>
      <button className="secondary" onClick={() => void run(async () => { await api('/admin/logout','POST'); setAuthenticated(false) })}><LogOut size={16}/> Sair</button>
    </aside>
    <main className="admin-main"><span className="eyebrow">PAINEL EVOTECH</span><h1>{panes.find(item => item[0] === pane)?.[1]}</h1>{catalog?.demo && <p>Ambiente demonstrativo · dados fictícios</p>}{error && <p className="notice" role="alert">{error}</p>}{message && <p className="notice" role="status">{message}</p>}
      {['dashboard','expenses','agenda','clients'].includes(pane) && <div className="range">
        <label>De<input type="date" value={range.start} onChange={event => updateRange('start',event.target.value)}/></label>
        <label>Até<input type="date" value={range.end} onChange={event => updateRange('end',event.target.value)}/></label>
        {pane !== 'clients' && <label>Profissional<select value={professional} onChange={event => { setProfessional(event.target.value); setPage(0) }}><option value="">Todas</option>{catalog?.team.map(person => <option key={person.id} value={person.id}>{person.name}</option>)}</select></label>}
      </div>}
      {report && ['dashboard','expenses'].includes(pane) && <>
        <div className="stats">{Object.entries({'Agendamentos de hoje':report.today, 'Pendentes':report.counts.pendente + report.counts.em_analise + report.counts.aguardando_sinal, 'Confirmados':report.counts.confirmado, 'Concluídos':report.counts.concluido, 'Faturamento':money(report.income), 'Despesas':money(report.expenses), 'Lucro estimado':money(report.profit), 'Sinais recebidos':money(report.signals), 'Sinais pendentes':money(report.pending)}).map(([name, value]) => <article className="panel stat" key={name}><small>{name}</small><strong>{value}</strong></article>)}</div>
        <div className="panel chart"><h2>Receita por data</h2>{Object.keys(report.byDay).length ? Object.entries(report.byDay).slice(-31).map(([date, value]) => <div key={date}><span>{displayDate(date)}</span><meter value={value} max={Math.max(...Object.values(report.byDay), 1)}/><strong>{money(value)}</strong></div>) : <p>Sem receita registrada no período.</p>}
        <h3>Receita por profissional</h3>{Object.entries(report.byProfessional).map(([name,value]) => <p key={name}>{name} · {money(value)}</p>)}
        {pane === 'expenses' && <a className="secondary" href={'/api/admin/finance.csv?' + query}>Exportar financeiro em CSV</a>}</div>
      </>}
      {fields[pane] && <><Editor key={pane} kind={pane} rows={rows} catalog={catalog} run={run} refresh={async () => { await refresh(); onSave() }}/><div className="form-actions"><button className="secondary" disabled={!page} onClick={() => setPage(page - 1)}>Anterior</button><button className="secondary" disabled={rows.length < 60} onClick={() => setPage(page + 1)}>Próxima página</button></div></>}
      {pane === 'agenda' && <>
        <div className="filters">{[['Diária',0],['Semanal',6],['Mensal',-1]].map(([label,days]) => <button key={label} onClick={() => {
          const start = days === -1 ? range.start.slice(0,8) + '01' : range.start
          const end = days === -1 ? new Date(Date.UTC(Number(start.slice(0,4)),Number(start.slice(5,7)),0)).toISOString().slice(0,10) : plusDays(start,Number(days))
          setRange({start,end}); setPage(0)
        }}>{label}</button>)}<button onClick={() => setManual(!manual)}>{manual ? 'Fechar formulário' : 'Agendamento manual'}</button><button onClick={() => setBlock(!block)}>{block ? 'Fechar bloqueio' : 'Bloquear horário'}</button><button onClick={() => void run(refresh)}>Atualizar</button></div>
        {manual && catalog && <BookingFlow catalog={catalog} initial="" online={navigator.onLine} manual onCreated={() => { void refresh().catch((err: Error) => setError(err.message)) }}/>}
        {block && <form className="panel" onSubmit={event => { event.preventDefault(); const data = Object.fromEntries(new FormData(event.currentTarget)); void run(async () => { await api('/admin/blocks','POST',data); await refresh() },'Intervalo bloqueado.') }}>
          <label>Profissional<select required name="professional"><option value="">Selecione</option>{catalog?.team.map(person => <option key={person.id} value={person.id}>{person.name}</option>)}</select></label><label>Data<input required name="date" type="date" defaultValue={day()}/></label><label>Início<input required name="start" type="time" defaultValue="09:00"/></label><label>Fim<input required name="end" type="time" defaultValue="18:00"/></label><label>Motivo<input required name="name" maxLength={100}/></label><button className="primary">Confirmar bloqueio</button>
        </form>}
      </>}
      {pane === 'clients' && <p><a className="secondary" href={'/api/admin/clients.csv?' + query}>Exportar histórico em CSV</a></p>}
      {['agenda','clients'].includes(pane) && <div className="panel"><h2>{pane === 'clients' ? 'Histórico de clientes' : 'Compromissos'}</h2>{!records.length && <p>Nenhum registro no período.</p>}{records.filter(row => pane !== 'clients' || row.phone).map(row => <article className="admin-record" key={row.id}><div><strong>{row.name} · {row.serviceName || 'Bloqueio'}</strong><p>{displayDate(row.date)} às {row.time} {row.professionalName && '· ' + row.professionalName}</p>{row.phone && <p>{row.phone}</p>}{row.notes && <p>{row.notes}</p>}{pane === 'clients' && row.phone && <button className="secondary danger" disabled={busy} onClick={() => {
        if (window.confirm('Excluir os dados pessoais deste contato de todas as reservas?')) void run(async () => {
          await api('/admin/clients/' + row.phone,'DELETE'); await refresh()
        },'Dados pessoais removidos.')
      }}>Anonimizar contato</button>}{row.reschedule && <p>Reagendamento solicitado · {row.reschedule}</p>}{row.proof && <p><a href={'/api/admin/media/' + row.proof} target="_blank" rel="noreferrer">Ver comprovante</a></p>}{row.photo && <p><a href={'/api/admin/media/' + row.photo} target="_blank" rel="noreferrer">Ver inspiração</a></p>}</div><div><span className="status">{labels[row.status]}</span>{pane === 'agenda' && catalog && row.service && ['pendente','confirmado','aguardando_sinal','em_analise'].includes(row.status) && <RescheduleForm key={[row.date,row.professional,row.time].join('/')} row={row} catalog={catalog} run={run} refresh={refresh} busy={busy}/>}{pane === 'agenda' && <div className="form-actions">{(row.status === 'bloqueado' || row.status === 'aguardando_sinal' ? ['cancelado'] : ['pendente','em_analise'].includes(row.status) ? ['confirmado','cancelado'] : row.status === 'confirmado' ? ['concluido','cancelado'] : []).map(status => <button className="secondary" key={status} disabled={busy} onClick={() => void run(async () => { await api('/admin/bookings/' + [row.professional,row.date,row.id].join('/'),'PATCH',{status}); await refresh() },'Agenda atualizada.')}>{status === 'confirmado' ? row.status === 'em_analise' ? 'Confirmar sinal' : 'Confirmar' : status === 'concluido' ? 'Concluir' : 'Cancelar'}</button>)}</div>}</div></article>)}
      <div className="form-actions"><button className="secondary" disabled={!page} onClick={() => setPage(page - 1)}>Anterior</button><button className="secondary" disabled={(page + 1) * 60 >= total} onClick={() => setPage(page + 1)}>Próxima página</button></div></div>}
      {pane === 'settings' && config && <Customize value={config} setValue={setConfig} run={run} onSave={onSave}/>}
      {pane === 'account' && catalog?.demo && <div className="panel"><h2>Dados demonstrativos</h2><p>A limpeza remove cadastros e reservas marcados como fictícios.</p><button type="button" className="secondary danger" onClick={() => { const confirmation = window.prompt('Digite LIMPAR DEMONSTRAÇÃO para confirmar.'); if (confirmation === 'LIMPAR DEMONSTRAÇÃO') void run(async () => { await api('/admin/demo/cleanup','POST',{confirmation}); onSave() },'Dados demonstrativos removidos.') }}>Limpar dados fictícios</button></div>}
      {pane === 'account' && <form className="panel admin-fields" onSubmit={event => credentials(event,true)}><h2>Alterar credenciais</h2><label>E-mail atual<input type="email" name="email" required/></label><label>Senha atual<input type="password" name="password" autoComplete="current-password" required/></label><label>Novo e-mail<input type="email" name="newEmail" required/></label><label>Nova senha<input type="password" name="newPassword" autoComplete="new-password" minLength={14} required/></label><button className="primary" disabled={busy}>Salvar credenciais</button></form>}
    </main>
  </div>
}
