const assert = require('node:assert/strict')
const { after, before, test } = require('node:test')
const { chromium, devices } = require('playwright-core')

const origin = process.env.BOOKING_TEST_URL || 'http://127.0.0.1:3000'
const booking = {
  id: 'booking-test', token: 'reservation-test', status: 'aguardando_sinal',
  name: 'Joana & Júlia', serviceName: 'Serviço salvo', date: '2030-01-20',
  time: '10:15', price: 8950,
}
let browser

before(async () => {
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH })
})
after(async () => { await browser?.close() })

async function setup(t, options = {}, { blocked = false, talita = false } = {}) {
  const context = await browser.newContext({ ...options, serviceWorkers: 'block' })
  t.after(() => context.close())
  await context.route(url => url.origin !== origin, route => route.abort())
  await context.route('https://wa.me/**', route => route.fulfill({ body: 'WhatsApp interceptado pelo teste' }))
  if (blocked) await context.addInitScript(() => { window.open = () => null })
  if (talita) {
    await context.route('**/api/public', async route => {
      const response = await route.fetch()
      const catalog = await response.json()
      catalog.settings.name = 'Talita'
      delete catalog.settings.bookingWhatsapp
      await route.fulfill({ response, json: catalog })
    })
  }
  await context.route('**/api/slots?**', route => route.fulfill({ json: ['09:00'] }))
  const page = await context.newPage()
  await page.goto(origin + '/#/agendar')
  await page.getByLabel('Serviço', { exact: true }).selectOption({ index: 1 })
  await page.getByLabel('Profissional', { exact: true }).selectOption({ index: 1 })
  const next = page.getByRole('button', { name: 'Continuar' })
  await next.click()
  await page.getByRole('button', { name: '09:00' }).click()
  await next.click()
  await page.getByLabel('Nome', { exact: true }).fill('Nome digitado')
  await page.getByLabel('WhatsApp', { exact: true }).fill('61999999999')
  await page.getByRole('checkbox').check()
  await next.click()
  return { page, context, confirm: page.getByRole('button', { name: 'Confirmar solicitação' }) }
}

function verifyMessage(href) {
  const url = new URL(href)
  assert.equal(url.origin + url.pathname, 'https://wa.me/5561993612172')
  assert.equal(url.searchParams.get('text').replace(/\u00a0/g, ' '), [
    'Olá, Josy! Gostaria de confirmar meu agendamento.',
    '',
    'Nome: Joana & Júlia',
    'Serviço: Serviço salvo',
    'Data: 20/01/2030',
    'Horário: 10:15',
    'Valor: R$ 89,50',
    '',
    'Aguardo sua confirmação. Obrigada!',
  ].join('\n'))
}

for (const [device, options] of [
  ['desktop', {}],
  ['Android', devices['Pixel 7']],
  ['iPhone', devices['iPhone 13']],
]) {
  test('redireciona somente após salvar e usa a resposta do servidor em ' + device, async t => {
    const { page, context, confirm } = await setup(t, options)
    let posts = 0
    const requestArrived = Promise.withResolvers()
    const release = Promise.withResolvers()
    await context.route('**/api/bookings', async route => {
      posts++
      requestArrived.resolve()
      await release.promise
      await route.fulfill({ status: 201, json: booking })
    })
    const popupEvent = context.waitForEvent('page')
    await confirm.click()
    const popup = await popupEvent
    try {
      await requestArrived.promise
      assert.equal(popup.url(), 'about:blank')
      assert.equal(await page.getByRole('link', { name: 'Abrir WhatsApp' }).count(), 0)
      await page.locator('form').evaluate(form => form.requestSubmit())
    } finally {
      release.resolve()
    }
    await popup.waitForURL('https://wa.me/**')
    verifyMessage(popup.url())
    verifyMessage(await page.getByRole('link', { name: 'Abrir WhatsApp' }).getAttribute('href'))
    await page.getByText('O agendamento aguarda o sinal.', { exact: false }).waitFor()
    assert.equal(await page.getByRole('link', { name: 'Consultar reserva' }).getAttribute('href'), '#/perfil?reserva=' + booking.token)
    assert.equal(posts, 1)
  })
}

test('oferece fallback no mesmo contexto quando a abertura automática é bloqueada', async t => {
  const { page, context, confirm } = await setup(t, devices['iPhone 13'], { blocked: true })
  await context.route('**/api/bookings', route => route.fulfill({ status: 201, json: booking }))
  await confirm.click()
  await page.getByRole('link', { name: 'Abrir WhatsApp' }).click()
  await page.waitForURL('https://wa.me/**')
  verifyMessage(page.url())
})

test('não abre o WhatsApp após conflito e fecha a janela de espera', async t => {
  const { page, context, confirm } = await setup(t)
  const seen = []
  context.on('request', request => { if (request.url().startsWith('https://wa.me/')) seen.push(request.url()) })
  await context.route('**/api/bookings', route => route.fulfill({
    status: 409, json: { detail: 'Este horário acabou de ser ocupado.' },
  }))
  const popupEvent = context.waitForEvent('page')
  await confirm.click()
  const popup = await popupEvent
  if (!popup.isClosed()) await popup.waitForEvent('close')
  await page.getByRole('alert').getByText('Este horário acabou de ser ocupado.').waitFor()
  assert.deepEqual(seen, [])
  assert.equal(await page.getByRole('link', { name: 'Abrir WhatsApp' }).count(), 0)
})

test('preserva a confirmação sem WhatsApp para Talita', async t => {
  const { page, context, confirm } = await setup(t, {}, { talita: true })
  await context.route('**/api/bookings', route => route.fulfill({ status: 201, json: booking }))
  await confirm.click()
  await page.getByRole('heading', { name: 'Solicitação registrada' }).waitFor()
  assert.equal(context.pages().length, 1)
  assert.equal(await page.getByRole('link', { name: 'Abrir WhatsApp' }).count(), 0)
})
