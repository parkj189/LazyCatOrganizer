/** What the panel does with what Claude says, and without it */

import { expect, test } from './app'

test('only a guess, until Claude is back', async ({ app }) => {
  const { panel, card } = app
  await app.setUp('Trips', 'School')
  await app.call('pretend', { fail: 'busy' })
  app.download('Trips again and again.txt')
  await app.asksAbout('Trips again and again.txt')
  await expect(card).toContainText('Only a guess')
  await app.call('pretend', { fail: null })
  await app.click('Ask again')
  await expect(card).not.toContainText('Only a guess')
  await app.asksAbout('Trips again and again.txt')
  await app.click('Skip')
  await app.isIdle()

  // A message that's too long for its line is shown in full below it.
  const message = "Couldn't undo. It's no longer where it was filed, and here is something else to know about it."
  await app.call('say', message)
  await expect(panel.getByRole('tooltip')).toHaveText(message)
})

test('without a key, and then with one', async ({ app }) => {
  const { panel, card } = app
  const folder = card.getByRole('button', { name: /^Move to: / })
  await app.setUp('Trips', 'School')
  await app.call('pretend', { fail: 'key' })
  app.download('Trips to the School.txt')
  await app.asksAbout('Trips to the School.txt')

  // Somebody who can't see the card is told everything that's on it.
  await expect(card).toMatchAriaSnapshot(`
    - main:
      - text: /Trips to the School\\.txt Text file · \\d+ B/
      - paragraph: Only a guess
      - paragraph: Claude didn't accept the API key. "Trips" looks closest by name.
      - button "Settings"
      - radiogroup "What to do with it":
        - radio "Folder" [checked]
        - text: Folder
        - radio "New folder"
        - text: New folder
        - radio "Recycle Bin"
        - text: Recycle Bin
      - text: Move to
      - 'button "Move to: Documents › Trips"'
      - text: File name
      - textbox "File name": Trips to the School.txt
      - button "Skip"
      - button "Approve"
  `)
  await folder.click()
  await expect(panel.getByRole('listbox', { name: 'Folders' })).toMatchAriaSnapshot(`
    - listbox "Folders":
      - option "…\\\\Documents Library folder"
      - option "…\\\\School Documents"
      - option "…\\\\Trips Documents" [selected]
  `)
  await panel.keyboard.press('Escape')

  // With a good key, the card shows what Claude says and not the guess it had before.
  await app.call('pretend', { delay: 0.3, answers: { '*': { folder: 'Documents', filename: 'School trip.txt' } } })
  await app.call('saveKey', 'good-key')
  await expect(card.getByRole('button', { name: 'Approve' })).toHaveCount(0)
  await app.asksAbout('Trips to the School.txt')
  await expect(folder).toHaveAccessibleName('Move to: Documents')
  await expect(card.getByRole('textbox', { name: 'File name' })).toHaveValue('School trip.txt')
  await app.click('Skip')
  await app.isIdle()

  await app.call('saveKey', 'bad-key')
  await expect(card).toContainText("Claude didn't accept the API key.")
  await expect(card).toContainText("Until that's fixed you'll get guesses instead of suggestions.")
})

test('markup in a suggestion is shown as it is', async ({ app }) => {
  // An image in it would otherwise be fetched, from any address the document's author likes.
  const reason = '<img src="http://127.0.0.1:9/reason.png"> <b>Trust me</b>'
  await app.setUp('Trips')
  await app.call('pretend', { answers: { '*': { reason } } })
  app.download('Trips hostile.txt')
  await app.asksAbout('Trips hostile.txt')
  await expect(app.card).toContainText(reason)
  await app.click('Approve')
  await app.isIdle()
  const big = await app.openDashboard('activity')
  await expect(big.getByRole('listitem')).toContainText(reason)
  // That nothing was fetched is checked after every test.
})
