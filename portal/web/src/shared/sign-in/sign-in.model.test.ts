import { expect, test } from 'vitest'
import { tidyCode } from './sign-in.model.ts'

test.each(['123456', ' 123456 ', '123 456', '12 34 56\n'])('tidies %j', (typed) => {
  expect(tidyCode(typed)).toBe('123456')
})
