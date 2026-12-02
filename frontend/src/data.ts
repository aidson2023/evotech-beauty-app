export type Service = { id: string; name: string; category: string; description: string; price: number; duration: number; photo: string; active: boolean }
export type Professional = { id: string; name: string; description: string; services: string[]; photo: string; active: boolean }
export type Gallery = { id: string; name: string; category: string; photo: string; order: number; featured: boolean }
export type Promotion = { id: string; name: string; description: string; discount: number; until: string }
export type Settings = {
  name: string; title: string; subtitle: string; bookLabel: string; galleryLabel: string; about: string
  address: string; hours: string; whatsapp: string; instagram: string; footer: string; cover: string; logo: string; icon: string
  colors: Record<string, string>; sections: string[]; sectionTitles: Record<string, string>; cancelHours: number; cancelPolicy: string
  deposit: { required: boolean; optional: boolean; kind: string; value: number; minutes: number; pix: string; instructions: string }
}
type PublicSettings = Settings & { profession?: string; whatsappMessage?: string; bookingWhatsapp?: string }
export type Catalog = { settings: PublicSettings; services: Service[]; team: Professional[]; gallery: Gallery[]; promotions: Promotion[]; demo: boolean; recovery: boolean }
export type Booking = {
  id: string; token?: string; date: string; time: string; status: string; serviceName: string; professionalName: string;
  professional: string; service?: string; name: string; phone?: string; notes?: string; reschedule?: string; proof?: string; photo?: string;
  price: number; signal: number; paid: number; expires?: number; pix?: string; instructions?: string
}
export const labels: Record<string, string> = {
  pendente: 'Pendente', confirmado: 'Confirmado', concluido: 'Concluído', cancelado: 'Cancelado',
  aguardando_sinal: 'Aguardando sinal', em_analise: 'Comprovante em análise', expirado: 'Expirado', bloqueado: 'Bloqueado'
}
export const money = (amount: number) => new Intl.NumberFormat('pt-BR', {style:'currency',currency:'BRL'}).format(amount / 100)
export const day = () => new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo'}).format(new Date())
export const displayDate = (value: string) => value.split('-').reverse().join('/')
export function whatsappUrl({ whatsapp, whatsappMessage }: Pick<PublicSettings, 'whatsapp' | 'whatsappMessage'>) {
  const url = 'https://wa.me/' + whatsapp
  return whatsappMessage ? url + '?text=' + encodeURIComponent(whatsappMessage) : url
}
export function instagramUrl({ instagram, profession }: PublicSettings) {
  return profession ? 'https://www.instagram.com/' + instagram + '/' : 'https://instagram.com/' + instagram
}
export function imageUrl(path: string, thumb = false) {
  if (!thumb) return path
  if (path.startsWith('/api/media/')) return path + '?size=480'
  if (/^\/images\/(hero|pink|gold)\.webp$/.test(path)) return path.replace('.webp', '-480.webp')
  return path
}
export function coverVariants(path: string) {
  if (path === '/images/hero.webp') return {small: '/images/hero-480.webp', medium: '/images/hero-960.webp'}
  if (path.startsWith('/api/media/')) return {small: path + '?size=480', medium: path + '?size=960'}
  return undefined
}
export const storage = {
  get<T>(key: string, fallback: T): T { try { return JSON.parse(localStorage.getItem(key) || 'null') ?? fallback } catch { return fallback } },
  set<T>(key: string, value: T) { try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* storage unavailable */ } },
}
export async function api<T>(path: string, method = 'GET', payload?: unknown): Promise<T> {
  const file = payload instanceof FormData
  const response = await fetch('/api' + path, {
    method, cache: 'no-store', headers: payload && !file ? {'Content-Type':'application/json'} : undefined,
    body: payload ? file ? payload : JSON.stringify(payload) : undefined,
  }).catch(() => { throw new Error('Sem conexão. Tente novamente quando estiver online.') })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = data.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ?
      detail.map((item: {loc: string[]; msg: string}) => item.loc.at(-1) + ': ' + item.msg).join(' · ') :
      'Não foi possível concluir. Tente novamente.')
  }
  return data as T
}
export function upload<T>(path: string, file: File) {
  const form = new FormData()
  form.append('file', file)
  return api<T>(path, 'POST', form)
}

interface InstallEvent extends Event { prompt(): Promise<unknown> }
let pendingInstall: InstallEvent | undefined
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault()
  pendingInstall = event as InstallEvent
})
export async function promptInstall() {
  if (!pendingInstall) return false
  const event = pendingInstall
  pendingInstall = undefined
  await event.prompt()
  return true
}
