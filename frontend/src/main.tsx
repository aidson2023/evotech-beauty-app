import { lazy, Suspense, useEffect, useState } from 'react'
import type { CSSProperties, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { CalendarDays, Clock3, Flower2, Heart, House, Images, Camera, MapPin, Menu, MessageCircle, Scissors, Sparkles, UserRound, X } from 'lucide-react'
import { api, coverVariants, imageUrl, instagramUrl, money, storage, whatsappUrl } from './data'
import type { Catalog, Gallery, Service } from './data'
import './style.css'

const BookingFlow = lazy(() => import('./booking'))
const Profile = lazy(() => import('./profile'))
const Admin = lazy(() => import('./admin'))

const nav = [
  { path: '/', name: 'Início', icon: House },
  { path: '/servicos', name: 'Serviços', icon: Sparkles },
  { path: '/agendar', name: 'Agendar', icon: CalendarDays },
  { path: '/galeria', name: 'Galeria', icon: Images },
  { path: '/perfil', name: 'Perfil', icon: UserRound },
]

export function Brand({ name, logo, profession = 'Esmalteria' }: { name: string; logo?: string; profession?: string }) {
  return <a className="brand" href="#/" aria-label={name + ', início'}>{logo ? <img src={imageUrl(logo, true)} alt="" width="43" height="43" decoding="async"/> : <span className="brand-icon"><Flower2 size={24} strokeWidth={1.3}/></span>}<span><strong>{name}</strong><small>{profession.toUpperCase()}</small></span></a>
}

function Heading({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return <div className="section-heading"><span className="eyebrow">{eyebrow}</span><h2>{title}</h2>{children}</div>
}

function ServiceCard({ item, select }: { item: Service; select: (id: string) => void }) {
  const Icon = item.category === 'Sobrancelhas' ? Scissors : item.name === 'Pedicure' ? Flower2 : Sparkles
  return <article className="service-card">
    {item.photo ? <img className="service-photo" loading="lazy" decoding="async" src={imageUrl(item.photo, true)} alt="" /> : <div className="service-icon"><Icon size={24} strokeWidth={1.5}/></div>}
    <h3>{item.name}</h3><p>{item.description}</p>
    <div className="service-meta"><span>{money(item.price)}</span><small><Clock3 size={14}/>{item.duration} min</small></div>
    <button className="service-link" onClick={() => select(item.id)}>Agendar</button>
  </article>
}

function GalleryGrid({ items, favorites, toggle, open }: { items: Gallery[]; favorites: string[]; toggle: (id: string) => void; open: (image: Gallery) => void }) {
  return <div className="gallery-grid">{items.map(item => <article className="gallery-tile" key={item.id}>
    <button className="gallery-open" onClick={() => open(item)}><img loading="lazy" decoding="async" src={imageUrl(item.photo, true)} alt={item.name}/><span>{item.name}</span></button>
    <button className="heart" onClick={() => toggle(item.id)} aria-label={favorites.includes(item.id) ? 'Remover dos favoritos' : 'Adicionar aos favoritos'} aria-pressed={favorites.includes(item.id)}><Heart size={19} fill={favorites.includes(item.id) ? 'currentColor' : 'none'}/></button>
  </article>)}</div>
}

function App() {
  const [route, setRoute] = useState(location.hash.slice(1) || '/')
  const [catalog, setCatalog] = useState<Catalog>()
  const [error, setError] = useState('')
  const [category, setCategory] = useState('Todos')
  const [galleryCategory, setGalleryCategory] = useState('Todas')
  const [favorites, setFavorites] = useState(storage.get<string[]>('favorites', []))
  const [lightbox, setLightbox] = useState<Gallery>()
  const [menu, setMenu] = useState(false)
  const [revision, setRevision] = useState(0)
  const [online, setOnline] = useState(navigator.onLine)
  useEffect(() => {
    const change = () => { setRoute(location.hash.slice(1) || '/'); setMenu(false); window.scrollTo(0, 0) }
    const connection = () => setOnline(navigator.onLine)
    window.addEventListener('hashchange', change); window.addEventListener('online', connection); window.addEventListener('offline', connection)
    return () => { window.removeEventListener('hashchange', change); window.removeEventListener('online', connection); window.removeEventListener('offline', connection) }
  }, [])
  useEffect(() => {
    if (!online) return
    let current = true
    api<Catalog>('/public').then(data => {
      if (!current) return
      setCatalog(data); setError('')
      const { name, profession } = data.settings
      document.title = profession ? name + ' – ' + profession : name + ' | Esmalteria'
      const icon = '/app-icon/192.png?v=' + encodeURIComponent(data.settings.icon)
      document.querySelectorAll<HTMLLinkElement>('link[rel="icon"], link[rel="apple-touch-icon"]').forEach(link => { link.href = icon })
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', data.settings.colors.bg)
    })
      .catch((err: Error) => { if (current) setError(err.message) })
    return () => { current = false }
  }, [online, revision])
  useEffect(() => {
    if (!lightbox) return
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setLightbox(undefined) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [lightbox])
  function toggle(id: string) {
    setFavorites(previous => {
      const next = previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id]
      storage.set('favorites', next)
      return next
    })
  }
  const [page, query] = route.split('?')
  const select = (id: string) => { location.hash = '/agendar?servico=' + encodeURIComponent(id) }
  if (page === '/admin') return <Suspense fallback={<div className="skeleton page" role="status">Carregando painel…</div>}><Admin catalog={catalog} onSave={() => setRevision(v => v + 1)}/></Suspense>
  if (!catalog) return <main className="container page">{error || !online ? <div className="panel"><h1>Conexão indisponível</h1><p role="alert">{error || 'Conecte-se à internet para acessar a agenda.'}</p><button className="primary" onClick={() => setRevision(v => v + 1)}>Tentar novamente</button></div> : <div className="skeleton" role="status">Carregando esmalteria…</div>}</main>
  const { settings: s, demo } = catalog
  const theme = Object.fromEntries(Object.entries(s.colors).map(([key, value]) => ['--' + key, value])) as CSSProperties
  const cover = s.cover || '/images/hero.webp'
  const variants = coverVariants(cover)
  const displayedGallery = [...catalog.gallery].sort((a, b) => Number(b.featured) - Number(a.featured) || a.order - b.order)
  const sections: Record<string, ReactNode> = {
    services: <section className="container section" key="services"><Heading eyebrow="NOSSO MENU" title={s.sectionTitles.services}><p>{demo ? 'Catálogo, preços e durações demonstrativos.' : 'Encontre o cuidado ideal para o seu momento de beleza.'}</p></Heading><div className="section-action"><a href="#/servicos">Ver todos os serviços</a></div><div className="service-grid">{catalog.services.slice(0, 4).map(item => <ServiceCard key={item.id} item={item} select={select}/>)}{!catalog.services.length && <p>Em breve, novos serviços por aqui.</p>}</div></section>,
    gallery: <section className="gallery-band" key="gallery"><div className="container section"><Heading eyebrow="GALERIA" title={s.sectionTitles.gallery}><p>Ideias para levar ao seu próximo atendimento.</p></Heading><div className="section-action"><a href="#/galeria">Explorar galeria</a></div><GalleryGrid items={displayedGallery.slice(0, 3)} favorites={favorites} toggle={toggle} open={setLightbox}/></div></section>,
    team: <section className="container section" key="team"><Heading eyebrow="NOSSA EQUIPE" title={s.sectionTitles.team}/><div className="team-grid">{catalog.team.map(person => <article className="panel team-card" key={person.id}>{person.photo ? <img src={imageUrl(person.photo, true)} alt="" loading="lazy" decoding="async" width="62" height="62"/> : <div className="service-icon"><UserRound size={25}/></div>}<div><h3>{person.name}</h3><p>{person.description}</p></div></article>)}</div></section>,
    promotions: catalog.promotions.length > 0 && <section className="container section" key="promotions"><Heading eyebrow="OFERTAS" title={s.sectionTitles.promotions}/><div className="team-grid">{catalog.promotions.map(p => <article className="panel" key={p.id}><h3>{p.name} · {p.discount}%</h3><p>{p.description}</p><small>Até {p.until.split('-').reverse().join('/')}</small></article>)}</div></section>,
    contact: <section className="contact-band" key="contact"><div className="container contact"><div><span className="eyebrow">{s.profession ? 'SOBRE A PROFISSIONAL' : 'A ESMALTERIA'}</span><h2>{s.sectionTitles.contact}</h2><p>{s.about}</p></div><div className="contact-details"><span><MapPin size={19}/>{s.address}</span><span><Clock3 size={19}/>{s.hours}</span>{s.whatsapp && <a href={whatsappUrl(s)}><MessageCircle size={19}/> WhatsApp</a>}{s.instagram && <a href={instagramUrl(s)}><Camera size={19}/> Instagram</a>}</div></div></section>,
  }
  return <div className="app" style={theme}>
    {demo && <div className="demo-banner"><span></span> Demonstração comercial não oficial</div>}
    <header className="site-header"><div className="container header-inner">
      <Brand name={s.name} logo={s.logo} profession={s.profession}/>
      <nav aria-label="Navegação principal" className={menu ? 'desktop-nav expanded' : 'desktop-nav'}>{nav.filter(item => item.path !== '/agendar').map(item => <a key={item.path} href={'#' + item.path} aria-current={page === item.path ? 'page' : undefined}>{item.name}</a>)}</nav>
      <a className="primary header-cta" href="#/agendar"><CalendarDays size={17}/> {s.bookLabel}</a>
      <button type="button" className="menu-toggle" aria-label={menu ? 'Fechar menu' : 'Abrir menu'} aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X/> : <Menu/>}</button>
    </div></header>
    {!online && <p className="notice offline" role="status">Você está offline. A confirmação de reservas requer conexão.</p>}
    <main>
      {page === '/' && <>
        <section className="hero"><div className="container hero-grid">
          <div className="hero-copy"><span className="eyebrow hero-label"><Sparkles size={15}/> BELEZA E AUTOCUIDADO</span><h1>{s.title.endsWith('cada detalhe.') ? <><span>{s.title.split('cada detalhe.')[0]}</span><em>cada detalhe.</em></> : s.title}</h1><p>{s.subtitle}</p>
          <div className="hero-actions"><a className="primary" href="#/agendar"><CalendarDays size={18}/>{s.bookLabel}</a><a className="secondary" href="#/galeria">{s.galleryLabel}</a></div>
          <span className="location"><MapPin size={17}/>{s.address}</span></div>
          <div className="hero-visual"><picture>{variants && <>
            <source media="(max-width: 520px) and (max-resolution: 1.4dppx)" srcSet={variants.small}/>
            <source media="(max-resolution: 1.4dppx), (max-width: 520px) and (max-resolution: 2.4dppx)" srcSet={variants.medium}/>
          </>}<img src={cover} alt={cover === '/images/hero.webp' ? 'Unhas em tom bordô e anéis dourados' : 'Foto de capa da esmalteria'} fetchPriority="high" decoding="async"/></picture><div className="hero-mark"><Flower2 size={28} strokeWidth={1.3}/></div></div>
        </div></section>
        {s.sections.map(section => sections[section])}
      </>}
      {page === '/servicos' && <section className="container page"><Heading eyebrow="NOSSO MENU" title="Serviços"><p>{demo ? 'Catálogo, preços e durações demonstrativos.' : 'Escolha o seu próximo cuidado.'}</p></Heading><div className="filters">{['Todos', ...new Set(catalog.services.map(item => item.category))].map(item => <button key={item} className={item === category ? 'selected' : ''} onClick={() => setCategory(item)}>{item}</button>)}</div><div className="service-grid">{catalog.services.filter(item => category === 'Todos' || item.category === category).map(item => <ServiceCard key={item.id} item={item} select={select}/>)}</div></section>}
      {page === '/galeria' && <section className="container page"><Heading eyebrow="INSPIRAÇÕES" title="Galeria"><p>Salve suas inspirações favoritas.</p></Heading><div className="filters">{['Todas', ...new Set(displayedGallery.map(item => item.category))].map(item => <button key={item} className={galleryCategory === item ? 'selected' : ''} onClick={() => setGalleryCategory(item)}>{item}</button>)}</div><GalleryGrid items={displayedGallery.filter(item => galleryCategory === 'Todas' || item.category === galleryCategory)} favorites={favorites} toggle={toggle} open={setLightbox}/></section>}
      {page === '/agendar' && <Suspense fallback={<div className="container page skeleton">Carregando agenda…</div>}><BookingFlow key={query} catalog={catalog} initial={new URLSearchParams(query).get('servico') || ''} online={online}/></Suspense>}
      {page === '/perfil' && <Suspense fallback={<div className="container page skeleton">Carregando perfil…</div>}><Profile key={query} catalog={catalog} initial={new URLSearchParams(query).get('reserva') || ''}><GalleryGrid items={displayedGallery.filter(item => favorites.includes(item.id))} favorites={favorites} toggle={toggle} open={setLightbox}/>{!favorites.length && <p>Você ainda não salvou inspirações. <a href="#/galeria">Explore a galeria</a>.</p>}</Profile></Suspense>}
      {!nav.some(item => item.path === page) && <section className="container page"><h1>Página indisponível</h1><a className="primary" href="#/">Voltar ao início</a></section>}
    </main>
    <footer className="site-footer"><div className="container"><Brand name={s.name} logo={s.logo} profession={s.profession}/><span>{s.footer}</span><a href="#/admin">Acesso administrativo</a></div></footer>
    <nav className="mobile-nav" aria-label="Navegação inferior">{nav.map(({ path, name, icon: Icon }) => <a key={path} href={'#' + path} aria-current={page === path ? 'page' : undefined}><Icon size={21}/><span>{name}</span></a>)}</nav>
    {lightbox && <div className="lightbox" role="dialog" aria-modal="true" aria-label={lightbox.name} onClick={() => setLightbox(undefined)}><button autoFocus aria-label="Fechar imagem" onClick={() => setLightbox(undefined)}><X/></button><img src={lightbox.photo} alt={lightbox.name} onClick={event => event.stopPropagation()}/></div>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => undefined))
}
