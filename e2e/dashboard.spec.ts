/** The big window: history, duplicates and settings */

import { existsSync, mkdirSync, unlinkSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from './app'

test('every page in both themes', async ({ app }) => {
  await app.setUp('Trips')
  app.download('Trips plan.txt')
  await app.asksAbout('Trips plan.txt')
  await app.click('Approve')
  await app.isIdle()
  const big = await app.openDashboard()
  for (const [theme, background] of [['light', 'rgb(243, 243, 243)'], ['dark', 'rgb(32, 32, 32)']] as const) {
    await app.call('setOption', 'theme', theme)
    for (const window of [app.panel, big])
      await expect(window.locator('html')).toHaveCSS('background-color', background)
    await app.click('Activity', big)
    await expect(big.getByRole('listitem')).toContainText('Trips plan.txt')
    await app.click('Duplicates', big)
    await expect(big.getByText('1 file checked. No duplicates.')).toBeVisible()
    await app.click('Settings', big)
    await expect(big.getByText('API key')).toBeVisible()
  }

  // Behind the taskbar button it's as good as closed.
  await app.hasSeen(['show'])
  await app.electron.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.minimize())
  await app.openDashboard('activity')
  await app.hasSeen(['minimize'], ['restore'], ['show'])
  await expect(big.getByRole('listitem')).toBeVisible()
})

test("undoing from the list, and what it says where that can't be done", async ({ app }) => {
  await app.setUp('Trips')
  for (let number = 10; number < 24; number++) app.download(`Trips ${number}.txt`)
  await expect(app.card).toContainText('Approve all 14')
  await app.call('approveAll', (await app.call('plan')).files.map(({ id }) => id))
  await app.isIdle()

  const big = await app.openDashboard('activity')
  const list = big.getByRole('list')
  const rows = big.getByRole('listitem')
  await expect(rows.first()).toHaveAttribute('aria-setsize', '14')
  await list.evaluate((list) => (list.scrollTop = 120))
  const entries = await app.call('history')
  await rows.nth(4).getByRole('button', { name: 'Undo' }).click()
  await expect(rows.nth(4)).toContainText('Undone')
  await expect.poll(() => existsSync(join(app.downloads, entries[4]!.name))).toBe(true)
  unlinkSync(entries[5]!.path)
  await rows.nth(5).getByRole('button', { name: 'Undo' }).click()
  await expect(rows.nth(5)).toContainText("Couldn't undo. ")
  expect(await list.evaluate((list) => list.scrollTop)).toBe(120)
})

test('duplicates', async ({ app }) => {
  await app.setUp()
  const copies = ['w1', 'w2', 'x1', 'x2'].map((name) =>
    app.write(join(app.documents, `${name}.bin`), name[0]!.repeat(name[0] === 'w' ? 999 : 998)),
  )
  const thereAre = () => copies.map((path) => existsSync(path)).filter(Boolean).length
  const big = await app.openDashboard('duplicates')
  const move = big.getByRole('button', { name: 'Move to Recycle Bin' })
  const all = big.getByRole('button', { name: 'Tick all copies' })
  const ticks = big.getByRole('checkbox')

  await expect(big.getByText('0 files selected, 0 B')).toBeVisible() // they could be there for a reason
  await expect(move).toBeDisabled()
  await all.click()
  await expect(big.getByText('2 files selected, 2.0 KB')).toBeVisible()
  await expect(all).toHaveCount(0)
  await expect(ticks.nth(0)).toBeDisabled() // one copy always has to stay
  await ticks.nth(1).click()
  await expect(ticks.nth(0)).toBeEnabled()

  // A look at another page doesn't change what's ticked.
  await app.click('Activity', big)
  await app.click('Duplicates', big)
  await expect(big.getByText('1 file selected, 998 B')).toBeVisible()

  await big.clock.install()
  await big.clock.pauseAt(Date.now() + 1000)
  await move.click()
  await expect(big.getByText('Move 1 file to the Recycle Bin?')).toBeVisible()
  const sure = big.getByRole('button', { name: 'Move them' })
  await expect(sure).toBeDisabled() // a double click is no answer
  await big.clock.runFor(700)
  await sure.click()
  await expect(big.getByText('1 copy moved to the Recycle Bin.')).toBeVisible()
  await expect(big.getByText('0 files selected, 0 B')).toBeVisible()
  await expect(move).toBeDisabled()
  expect(thereAre()).toBe(3)

  await app.click('Activity', big)
  await app.click('Undo', big)
  await expect.poll(thereAre).toBe(4)
})

test('folders and other settings', async ({ app }) => {
  await app.setUp()
  const [one, two, other] = ['One', 'Two', 'Other'].map((name) => join(app.world, name)) as [string, string, string]
  for (const folder of [one, two, other]) mkdirSync(folder)
  const big = await app.openDashboard('settings')
  await app.hasSeen(['show'])
  await app.pick(one)
  await app.click('Add a folder to sort into', big)
  await app.hasSeen(['dialog', 'Sort files into this folder'])
  await app.call('addLibraryFolder', two)
  await app.pick(other)
  await app.click('Change', big)
  await app.hasSeen(['dialog', 'Watch this folder for new files'])
  for (const folder of [one, two, other]) await expect(big.getByText(folder)).toBeVisible()

  const start = big.getByRole('switch', { name: 'Start with Windows' })
  await start.click()
  await expect(start).toBeChecked()
  const model = big.getByRole('radio', { name: 'Haiku' })
  await model.click()
  await expect(model).toBeChecked()
  await app.click('Open the log folder', big)
  await app.hasSeen(['open', join(app.world, 'home', 'logs')])

  // Whatever the Tab key gets to can be seen.
  for (let count = 0; count < 24; count++) {
    await big.keyboard.press('Tab')
    const [what, top, bottom, height] = await big.evaluate(() => {
      const { top, bottom } = document.activeElement!.getBoundingClientRect()
      return [document.activeElement!.outerHTML, top, bottom, innerHeight] as const
    })
    expect(top, what).toBeGreaterThanOrEqual(0)
    expect(bottom, what).toBeLessThanOrEqual(height)
  }

  // After removing a folder the next one is right under the pointer.
  const crosses = big.getByRole('button', { name: 'Stop using this folder' })
  await expect(crosses).toHaveCount(3)
  await big.clock.install()
  await big.clock.pauseAt(Date.now() + 1000)
  await crosses.nth(1).click()
  await expect(crosses).toHaveCount(2)
  await big.mouse.down()
  await big.mouse.up()
  await expect(crosses.nth(1)).toBeDisabled()
  await big.clock.runFor(700)
  await expect(crosses.nth(1)).toBeEnabled()
  await expect(big.getByText(two)).toBeVisible()
  await expect(big.getByText(one)).toHaveCount(0)
})

test('another API key', async ({ app }) => {
  const complaint = "Windows Credential Manager didn't accept the key."
  await app.setUp()
  await app.call('pretend', { fail: 'key' })
  await app.call('saveKey', 'old-key')
  const big = await app.openDashboard('settings')
  const box = big.getByLabel('Paste your key from platform.claude.com')
  await expect(big.getByText('Kept in Windows Credential Manager.')).toBeVisible()
  await expect(box).toHaveCount(0)
  await app.click('Replace', big)
  await expect(box).toBeFocused()
  await box.press('Enter') // that's no way to delete it
  await expect(big.getByText('Paste your API key here first.')).toBeVisible()

  // A complaint about one key is gone when the next one is typed.
  await app.call('pretend', { keys_accepted: false })
  await box.fill('one')
  await app.click('Save', big)
  await expect(big.getByText(complaint)).toBeVisible()
  await expect(box).toHaveAccessibleDescription(complaint)
  await expect(box).toBeFocused()
  await app.click('Cancel', big)
  await expect(big.getByText(complaint)).toHaveCount(0)
  await expect(box).toHaveCount(0)
  await app.click('Replace', big)
  await box.fill('two')
  await app.click('Save', big)
  await expect(big.getByText(complaint)).toBeVisible()
  await box.fill('good-key')
  await expect(big.getByText(complaint)).toHaveCount(0)
  await app.call('pretend', { keys_accepted: true })
  await app.click('Save', big)
  await expect(big.getByText('Connected.')).toBeVisible()
  await expect(box).toHaveCount(0)

  await app.click('Remove', big)
  await expect(big.getByText('Without a key, suggestions are only guesses based on folder names.')).toBeVisible()
  await expect(big.getByRole('button', { name: 'Look for a sign-in' })).toBeVisible()
  await expect(box).toBeVisible()
})
