/** The windows themselves, the icon in the tray, and what appears when */

import { execFile } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { promisify } from 'node:util'
import electron from 'electron'
import { App, expect, test } from './app'

const NAME = 'LazyCatOrganizer'
const GOODBYE = ['balloon', NAME, "I'm still watching from down here. Click my icon to bring me back."]

/** What's on the cat's stage */
const scene = ({ panel }: App) => panel.locator('canvas').evaluate((canvas: HTMLCanvasElement) => canvas.toDataURL())

async function standsStill(app: App) {
  const before = await scene(app)
  await app.panel.waitForTimeout(300)
  return (await scene(app)) === before
}

const choose = (app: App, label: string) =>
  app.electron.evaluate((_, label) => stage.menu.items.find((item) => item.label === label)!.click(), label)

test('minimizing, hiding and coming back', async ({ app }) => {
  const { panel } = app
  const windows = () => app.electron.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map(({ id }) => id))
  const before = await windows()
  await app.click('Minimize')
  await app.hasSeen(['minimize'])
  await app.clickTray()
  await app.hasSeen(['restore'], ['show'])

  // Escape, a click on the tray icon and "Close window" in the taskbar all put it away.
  // Only the first time there's a word about where it has gone.
  const putAway = [
    () => panel.keyboard.press('Escape'),
    () => app.clickTray(),
    () => app.electron.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.close()),
  ]
  for (const [index, hide] of putAway.entries()) {
    await hide()
    await app.hasSeen(['hide'], ...(index ? [] : [GOODBYE]))
    await app.clickTray()
    await app.hasSeen(['show'])
  }
  expect(await windows()).toEqual(before) // it has always been the same one

  await choose(app, 'Pause watching')
  await expect(panel.getByRole('button', { name: 'Resume watching' })).toBeVisible()
  await choose(app, 'Resume watching')
  await expect(panel.getByRole('button', { name: 'Pause watching' })).toBeVisible()
  await choose(app, 'Find duplicate files')
  await app.hasSeen(['show'])
})

test('moving the panel, and starting again', async ({ world }) => {
  const first = await App.launch(world)
  await first.hasSeen(['show'])
  await first.setUp('Trips')
  const place = (app: App) =>
    app.electron.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.getBounds())
  const { x, y } = await place(first)
  await first.panel.mouse.move(60, 60)
  await first.panel.mouse.down()
  await first.panel.mouse.move(70, 60)
  await first.electron.evaluate(() => void (stage.mouse = { x: -150, y: -50 }))
  await expect.poll(() => place(first)).toMatchObject({ x: x - 150, y: y - 50 })
  await first.panel.mouse.up()
  await first.electron.evaluate(() => void (stage.mouse = { x: 0, y: 0 }))
  await first.panel.waitForTimeout(800) // it's remembered once it rests
  expect(await place(first)).toMatchObject({ x: x - 150, y: y - 50 })

  // While it's running, starting it once more only brings it to the front.
  const { args, env } = App.command(world)
  await promisify(execFile)(electron as unknown as string, args, { env })
  await first.hasSeen(['show'])
  await first.close()

  // As it's started by Windows, it stays in the tray. Being put away once tells the cat to rest.
  const second = await App.launch(world, '--quiet')
  await second.isIdle()
  await second.hasSeen(['hide'])
  expect(await place(second)).toMatchObject({ x: x - 150, y: y - 50 })
  await second.clickTray()
  await second.hasSeen(['show'])
  // Quitting wasn't taken for closing the panel, so nobody has heard yet where the cat is.
  await second.panel.keyboard.press('Escape')
  await second.hasSeen(['hide'], GOODBYE)
  await second.close()
})

test('the panel comes up by itself when a file needs an answer', async ({ app }) => {
  const { panel } = app
  await app.setUp('Trips')
  await panel.keyboard.press('Escape')
  await app.hasSeen(['hide'], GOODBYE)
  await app.call('pretend', { may_interrupt: false })
  app.download('Trips again.txt')
  await app.asksAbout('Trips again.txt')
  await panel.waitForTimeout(300)
  await app.hasSeen() // not during a presentation
  await app.call('pretend', { may_interrupt: true })
  await app.hasSeen(['showInactive']) // and without taking the keyboard away from anybody
  expect(await app.electron.evaluate(() => stage.hint)).toBe(`${NAME}\n1 file waiting for you`)
  await app.click('Skip')
  await app.isIdle()
  await app.click('Minimize')
  await app.hasSeen(['minimize'])
  app.download('Trips and again.txt')
  await app.hasSeen(['showInactive'])

  // Those who like that better get a notification, one for all that came together.
  await app.click('Skip')
  await app.isIdle()
  await app.call('setOption', 'popup', false)
  await app.clickTray()
  await app.hasSeen(['hide'])
  app.download('Trips x.txt')
  await app.asksAbout('Trips x.txt')
  app.download('Trips y.txt')
  await app.hasSeen(['balloon', '2 files need an answer', 'Trips x.txt and 1 more'])
  await app.electron.evaluate(() => void stage.tray.emit('balloon-click'))
  await app.hasSeen(['show'])
})

test('the cat', async ({ app }) => {
  const { panel } = app
  await app.setUp('Trips')
  await expect.poll(() => standsStill(app)).toBe(false)

  // There's no need to move while nobody can see it.
  const pretend = (state: string) =>
    panel.evaluate((state) => {
      Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
      document.dispatchEvent(new Event('visibilitychange'))
    }, state)
  await pretend('hidden')
  expect(await standsStill(app)).toBe(true)
  await pretend('visible')
  await expect.poll(() => standsStill(app)).toBe(false)

  // With animations switched off in Windows, it goes from pose to pose.
  await panel.emulateMedia({ reducedMotion: 'reduce' })
  await expect.poll(() => standsStill(app)).toBe(true)
  const resting = await scene(app)
  app.download('Trips once more.txt')
  await app.asksAbout('Trips once more.txt')
  await expect.poll(() => scene(app)).not.toBe(resting)
  const holding = await scene(app)
  await panel.mouse.click(190, 90) // no heart, which would stay there
  await panel.waitForTimeout(200)
  expect(await scene(app)).toBe(holding)
  await app.click('Skip')
  await app.isIdle()
  await expect.poll(() => scene(app)).not.toBe(holding)
})

test('a damaged history', async ({ world }) => {
  mkdirSync(join(world, 'home'))
  writeFileSync(join(world, 'home', 'lazycat.db'), 'This is no database.'.repeat(500))
  const app = await App.launch(world)
  await app.hasSeen(
    ['balloon', NAME, "The file with the history was damaged, so I had to start a new one. Your files aren't affected."],
    ['show'],
  )
  await expect(app.card).toContainText('Where do you keep your files?')
  await app.close()
})

test('a double click opens only one folder dialog', async ({ app }) => {
  await app.electron.evaluate(({ dialog }) => {
    const ask = dialog.showOpenDialog as unknown as (...args: unknown[]) => Promise<unknown>
    dialog.showOpenDialog = (async (...args: unknown[]) => {
      const answer = await ask(...args)
      await new Promise((resolve) => setTimeout(resolve, 500))
      return answer
    }) as never
  })
  await app.card.getByRole('button', { name: 'Choose a folder' }).dblclick({ delay: 50 })
  await app.panel.waitForTimeout(700)
  await app.hasSeen(['dialog', 'Where do you keep your files?'])
})
