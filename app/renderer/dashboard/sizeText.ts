/** Like format_size in Python */
export function sizeText(size: number) {
  if (size < 1024) return `${size} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let unit = 0
  for (size /= 1024; size >= 1024 && unit < 3; unit++) size /= 1024
  return `${size.toFixed(1)} ${units[unit]}`
}
