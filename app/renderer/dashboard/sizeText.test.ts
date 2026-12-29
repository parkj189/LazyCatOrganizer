import { expect, test } from 'vitest'
import { sizeText } from './sizeText'

test.each([
  [0, '0 B'],
  [1023, '1023 B'],
  [1024, '1.0 KB'],
  [1996, '1.9 KB'],
  [5_000_000, '4.8 MB'],
  [3_000_000_000, '2.8 GB'],
  [9e15, '8185.5 TB'],
])('%i is %s', (size, text) => expect(sizeText(size)).toBe(text))
