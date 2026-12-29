/** Deciding where files go, on the panel */

import { existsSync, readFileSync, unlinkSync } from 'node:fs'
import { basename, join } from 'node:path'
import { expect, test } from './app'

test('approving, undoing and choosing another folder', async ({ app }) => {
  const { panel, card } = app
  const folder = card.getByRole('button', { name: /^Move to: / })
  const search = panel.getByRole('combobox', { name: 'Search your folders' })
  const name = card.getByRole('textbox', { name: 'File name' })
  await app.setUp('Trips', 'Finance/Invoices', 'School', 'R&D')
  await expect(card).toContainText('Nothing filed yet')

  app.download('Trips plan.txt')
  await app.asksAbout('Trips plan.txt')
  await app.click('Approve')
  await app.hasFiled('Trips/Trips plan.txt')
  await expect(panel.getByRole('banner')).toContainText('Moved to Trips')
  await app.click('Undo')
  await app.asksAbout('Trips plan.txt')

  // The list starts at the folder that's chosen already.
  await folder.click()
  await expect(search).toBeFocused()
  await search.press('Enter')
  await expect(search).toHaveCount(0)
  await expect(folder).toHaveAccessibleName('Move to: Documents › Trips')
  await expect(folder).toBeFocused()

  // Enter goes by what has been typed, even if the list is still on its way.
  await folder.press('ArrowDown')
  await expect(search).toBeFocused()
  await panel.keyboard.type('schoo')
  await panel.keyboard.press('Enter')
  await expect(folder).toHaveAccessibleName('Move to: Documents › School')

  await folder.click()
  await search.fill('i')
  // Names that begin with it, then names that have it. Paths that have it come last, as the one of this test may.
  await expect(panel.getByRole('option')).toContainText(['Invoices', 'Finance', 'Trips'])
  await search.press('ArrowDown')
  await expect(panel.getByRole('option').nth(1)).toHaveId((await search.getAttribute('aria-activedescendant'))!)
  await search.fill('nowhere')
  await expect(panel.getByText('No folder matches.')).toBeVisible()
  await search.press('Escape')
  await expect(folder).toHaveAccessibleName('Move to: Documents › School')

  await name.fill('bad?.txt')
  await app.click('Approve')
  await expect(card).toContainText("The name can't contain any of")
  await expect(name).toBeFocused()
  await name.fill('good.txt')
  await expect(card).not.toContainText("The name can't contain any of")
  await name.press('Enter')
  await app.hasFiled('School/good.txt')
  await expect(card).toContainText('Recently filed')
  await expect(card).toContainText('good.txt')
})

test("what's still being typed when the next file comes isn't meant for that one", async ({ app }) => {
  const name = app.card.getByRole('textbox', { name: 'File name' })
  await app.setUp('Trips')
  app.download('Trips one.txt')
  await app.asksAbout('Trips one.txt')
  app.download('Trips two.txt')
  await expect(app.card).toContainText('1 more')
  await name.fill('first')
  await name.press('Enter')
  await app.asksAbout('Trips two.txt')
  await app.panel.keyboard.type('abc')
  await expect(name).toHaveValue('Trips two.txt')
  await app.hasFiled('Trips/first.txt')
})

test('a new folder, the Recycle Bin, and a file that disappears', async ({ app }) => {
  const { panel, card } = app
  await app.setUp('Trips')
  app.download('Trips photo.png')
  await app.asksAbout('Trips photo.png')
  await card.getByText('New folder').click()
  await card.getByRole('textbox', { name: 'Name of the new folder' }).fill('Italy/Rome')
  await app.click('Approve')
  await app.hasFiled('Trips/Italy/Rome/Trips photo.png')

  app.write(join(app.documents, 'same.bin'), 'twin'.repeat(99))
  const copy = app.download('copy.bin', 'twin'.repeat(99))
  await app.asksAbout('copy.bin')
  await expect(card).toContainText('You already have this exact file')
  await expect(card.getByRole('radio', { name: 'Recycle Bin' })).toBeChecked()
  await expect(card.getByRole('textbox')).toHaveCount(0)
  await app.click('Show')
  await app.hasSeen(['reveal', join(app.documents, 'same.bin')])
  await app.click('Approve')
  await app.isIdle()
  expect(existsSync(copy)).toBe(false)
  expect(readFileSync(join(app.documents, 'same.bin'), 'utf8')).toBe('twin'.repeat(99))

  // An open list of folders goes away together with the file it was about.
  const first = app.download('Trips a.txt')
  await app.asksAbout('Trips a.txt')
  const second = app.download('Trips b.txt')
  for (const file of [first, second]) {
    await app.asksAbout(basename(file))
    await card.getByRole('button', { name: /^Move to: / }).click()
    await expect(panel.getByRole('listbox')).toBeVisible()
    unlinkSync(file)
    await expect(panel.getByRole('listbox')).toHaveCount(0)
  }
  await app.isIdle()
})

test("several at once, and a double click that doesn't approve the next one unseen", async ({ app }) => {
  const { panel, card } = app
  const approve = card.getByRole('button', { name: 'Approve', exact: true })
  await app.setUp('Trips')
  for (const number of [0, 1, 2, 3]) {
    app.download(`Trips ${number}.txt`)
    await expect(card).toContainText(number ? `${number} more` : 'Trips 0.txt')
  }
  await expect(card).toContainText('Approve all 4')
  await expect(approve).toBeEnabled()

  await panel.clock.install()
  await panel.clock.pauseAt(Date.now() + 1000)
  await approve.click()
  await app.asksAbout('Trips 1.txt')
  await expect(approve).toBeDisabled()
  await panel.mouse.down()
  await panel.mouse.up()
  await panel.clock.runFor(400)
  await expect(approve).toBeDisabled()
  await panel.clock.runFor(100)
  await expect(approve).toBeEnabled()
  await expect(card).toContainText('Trips 1.txt')
  await panel.clock.resume()

  for (const goBack of [() => app.click('Back'), () => panel.keyboard.press('Escape')]) {
    await app.click('Approve all 3')
    await expect(card).toContainText('Approve all 3 as suggested?')
    await expect(card.getByRole('listitem')).toHaveText(['Trips 1.txt', 'Trips 2.txt', 'Trips 3.txt'].map((name) => new RegExp(name)))
    await goBack()
    await expect(card).not.toContainText('as suggested?')
  }
  await app.hasSeen() // it's only the list that Escape closes, not the panel
  await app.click('Approve all 3')
  await expect(card).toContainText('Approve all 3 as suggested?')
  await app.click('Approve all 3')
  await expect(panel.getByRole('banner')).toContainText('3 files done')
  await app.isIdle()
  for (const number of [0, 1, 2, 3]) await app.hasFiled(`Trips/Trips ${number}.txt`)

  // Undo is about all three.
  await app.click('Undo')
  await expect(card).toContainText('Approve all 3')
})

for (const [button, filed] of [['Approve all 2', 2], ['Back', 0]] as const)
  test(`a double click on "${button}" in the list doesn't answer the card behind it`, async ({ app }) => {
    const { panel, card } = app
    await app.setUp('Trips')
    await app.call('pretend', { answers: { 'Trips unsure.txt': { action: 'ask_user' } } })
    app.download('Trips unsure.txt')
    await app.asksAbout('Trips unsure.txt')
    app.download('Trips a.txt')
    app.download('Trips b.txt')
    await app.click('Approve all 2')
    await expect(card).toContainText('One file without a clear suggestion stays here.')
    await card.getByRole('button', { name: button, exact: true }).hover()
    for (const clickCount of [1, 2]) {
      await panel.mouse.down({ clickCount })
      await panel.mouse.up({ clickCount })
      await panel.waitForTimeout(120)
    }
    await expect(card.getByRole('button', { name: 'Approve', exact: true })).toBeEnabled()
    await expect.poll(async () => (await app.call('history')).length).toBe(filed)
    await app.asksAbout('Trips unsure.txt')
  })
