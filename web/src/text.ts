export function optionalText(value?: string | null) {
  const text = value?.trim()
  return text && !/^(null|none|undefined)$/i.test(text) ? text : null
}
