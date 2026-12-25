import { answerTo, anthropic, openai, typesafe } from '../../../api/sdks.ts'
import type { Sdk } from '../playground.types.ts'
import { useRun } from '../run/run.queries.ts'
import type { Ask } from '../run/run.types.ts'
import { fromAnthropic, fromOpenai, fromTypesafe } from './models.model.ts'
import type { Listed, LookUp } from './models.types.ts'

const ASKS: Record<Sdk, Ask<LookUp, Listed[]>> = {
  openai: async ({ model }, { signal }) => {
    const { models } = await openai()
    if (model) return [fromOpenai(await answerTo(models.retrieve(model, { signal })))]
    return (await answerTo(models.list({ signal }))).data.map(fromOpenai)
  },
  anthropic: async ({ model }, { signal }) => {
    const { models } = await anthropic()
    if (model) return [fromAnthropic(await answerTo(models.retrieve(model, {}, { signal })))]
    return (await answerTo(models.list({}, { signal }))).data.map(fromAnthropic)
  },
  typesafe: async (_, { signal }) => {
    const { models } = await typesafe()
    return (await answerTo(models.list({ signal }))).map(fromTypesafe)
  },
}

/** Asks for the models as a program with that SDK would. */
export function useModels(sdk: Sdk) {
  return useRun(ASKS[sdk])
}
