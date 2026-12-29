import {
  type HTMLAttributes, type ReactNode, type Ref, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState,
} from 'react'
import styles from './List.module.css'

export interface ListHandle {
  /** Scrolls just far enough to see this item. */
  reveal(index: number): void
}

interface Props<Item> extends Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  items: Item[]
  /** What tells one item from another */
  keyOf: (item: Item) => string | number
  /** How high an item is, if it isn't the same for all */
  itemHeight: number | ((item: Item) => number)
  gap?: number
  children: (item: Item, index: number) => ReactNode
  handle?: Ref<ListHandle>
}

const SPARE = 200 // pixels above and below that are kept ready

/** A list that scrolls. It can be as long as it likes, because only the part in sight exists. */
export function List<Item>({
  items, keyOf, itemHeight, gap = 0, children, handle, className = '', role = 'list', ...rest
}: Props<Item>) {
  const box = useRef<HTMLDivElement>(null)
  const [sight, setSight] = useState({ top: 0, height: 0 })
  const tops = useMemo(() => {
    const tops = [0]
    for (const item of items)
      tops.push(tops.at(-1)! + (typeof itemHeight === 'number' ? itemHeight : itemHeight(item)) + gap)
    return tops
  }, [items, itemHeight, gap])

  const look = () => {
    const { scrollTop: top, clientHeight: height } = box.current!
    setSight((sight) => (sight.top === top && sight.height === height ? sight : { top, height }))
  }
  useLayoutEffect(() => {
    const observer = new ResizeObserver(look)
    observer.observe(box.current!)
    look()
    return () => observer.disconnect()
  }, [])

  useImperativeHandle(handle, () => ({
    reveal(index) {
      const list = box.current!
      const bottom = tops[index + 1]! - gap
      list.scrollTop = Math.min(tops[index]!, Math.max(list.scrollTop, bottom - list.clientHeight))
    },
  }))

  const inSight = items.keys().filter((index) => tops[index + 1]! > sight.top - SPARE
    && tops[index]! < sight.top + sight.height + SPARE)
  return (
    <div {...rest} ref={box} role={role} className={`${styles.list} ${className}`} onScroll={look}>
      <div className={styles.all} style={{ height: Math.max(0, tops.at(-1)! - gap) }} role="presentation">
        {Array.from(inSight, (index) => (
          <div
            key={keyOf(items[index]!)}
            className={styles.item}
            style={{ top: tops[index], height: tops[index + 1]! - tops[index]! - gap }}
            {...(role === 'list'
              ? { role: 'listitem', 'aria-setsize': items.length, 'aria-posinset': index + 1 }
              : { role: 'presentation' })}
          >
            {children(items[index]!, index)}
          </div>
        ))}
      </div>
    </div>
  )
}
