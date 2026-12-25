import type { Balance, CustomerCredit, PriceForSale } from '../../api/generated/customer.ts'
import { money } from '../../shared/money/money.model.ts'
import { moment } from '../../shared/time/time.model.ts'
import type { AccountProps, Sample } from './home.types.ts'

export function accountOf(found: Balance, credits: readonly CustomerCredit[]): AccountProps {
  const { billing, available, balance, held, currency } = found
  return {
    balance:
      billing === 'unlimited'
        ? null
        : {
            available: money(available, currency),
            total: money(balance, currency),
            held: money(held, currency),
            empty: Number(available) <= 0,
          },
    credits: credits
      .toSorted((a, b) => b.created - a.created)
      .map((credit, place) => ({
        key: `${credit.created}-${place}`,
        at: moment(credit.created),
        amount: money(credit.amount, credit.currency),
      })),
  }
}

/** How to reach the gateway with each SDK. A retry there can be a second paid request. */
export function samplesFor(url: string, prices: readonly PriceForSale[]): Sample[] {
  const model = prices.find((price) => price.unit === 'token')?.model ?? 'the-model-you-want'
  return [
    {
      name: 'OpenAI SDK',
      code: `from openai import OpenAI

client = OpenAI(
    base_url="${url}/v1",
    api_key="your key",
    max_retries=0,
)
answer = client.chat.completions.create(
    model="${model}",
    messages=[{"role": "user", "content": "Hello"}],
)
print(answer.choices[0].message.content)`,
    },
    {
      name: 'Anthropic SDK',
      code: `from anthropic import Anthropic

client = Anthropic(
    base_url="${url}",
    api_key="your key",
    max_retries=0,
)
answer = client.messages.create(
    model="${model}",
    max_tokens=1000,
    messages=[{"role": "user", "content": "Hello"}],
)
print(answer.content[0].text)`,
    },
    {
      name: 'TypeSafe SDK, for decision models',
      code: `from typesafe_sdk import Noul, RetryPolicy, TypeSafeClient

client = TypeSafeClient(
    base_url="${url}",
    api_key="your key",
    model="the-decision-model-you-want",
    retry=RetryPolicy(max_retries=0),
    compression=False,
)
answer = client.system_one(
    state="The parcel arrived damaged.",
    questions={"needs_help": Noul(instructions="Does the customer need help?")},
)
print(answer.nouls["needs_help"].noul)`,
    },
    {
      name: 'Without an SDK',
      code: `curl ${url}/v1/chat/completions \\
  -H "Authorization: Bearer your key" \\
  -H "Content-Type: application/json" \\
  -d '{"model": "${model}", "messages": [{"role": "user", "content": "Hello"}]}'`,
    },
  ]
}
