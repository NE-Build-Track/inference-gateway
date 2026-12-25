/** People paste a code with spaces around it or inside it. */
export function tidyCode(typed: string): string {
  return typed.replace(/\s/g, '')
}
